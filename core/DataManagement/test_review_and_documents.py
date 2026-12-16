"""Tests for Quality Control (who reviews what, and what approving or sending back does) and for the
File Archive (who may file, change and delete a document, and where).

Run from core/:  python manage.py test DataManagement
"""
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from Base.models import AnnualData, Document, Indicator, MonthData

from .tests import Register

MEDIA = tempfile.mkdtemp(prefix='tsms-test-media-')
MODAL = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}


def tearDownModule():
    shutil.rmtree(MEDIA, ignore_errors=True)


class QualityControl(Register):
    """`manager` reviews Prices (the inflation indicator); `other_manager` reviews Health (mortality)."""

    def setUp(self):
        self.waiting = MonthData.objects.create(
            indicator=self.inflation, for_datapoint=self.year, for_month=self.months[0],
            performance=9.3, is_verified=False, submitted_by=self.importer,
        )
        self.second = MonthData.objects.create(
            indicator=self.inflation, for_datapoint=self.year, for_month=self.months[1],
            performance=8.1, is_verified=False, submitted_by=self.importer,
        )
        self.foreign = AnnualData.objects.create(
            indicator=self.mortality, for_datapoint=self.year, performance=41, is_verified=False,
        )

    def decide(self, user, kind, **post):
        self.client.force_login(user)
        return self.client.post(reverse('bulk_verify', args=[kind]), post)

    def test_only_managers_and_administrators_open_quality_control(self):
        url = reverse('verification_dashboard')
        self.assertEqual(self.client.get(url).status_code, 302)          # signed out: to the sign-in page
        for person, expected in ((self.importer, 403), (self.outsider, 403), (self.manager, 200), (self.admin, 200)):
            self.client.force_login(person)
            self.assertEqual(self.client.get(url).status_code, expected, person.username)

    def test_a_reviewer_sees_only_what_is_theirs(self):
        self.client.force_login(self.manager)
        page = self.client.get(reverse('verification_dashboard'))
        self.assertEqual(page.context['waiting'], 2)
        self.assertEqual({tab['key']: tab['count'] for tab in page.context['tabs']}['annual'], 0)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('verification_dashboard')).context['waiting'], 3)

    def test_an_importer_and_a_roleless_account_cannot_decide(self):
        for person in (self.importer, self.outsider):
            self.assertEqual(self.decide(person, 'month', row_verify=self.waiting.id).status_code, 403)
        self.waiting.refresh_from_db()
        self.assertFalse(self.waiting.is_verified)

    def test_a_manager_approves_one_row(self):
        self.decide(self.manager, 'month', row_verify=self.waiting.id)
        self.waiting.refresh_from_db()
        self.second.refresh_from_db()
        self.assertTrue(self.waiting.is_verified)
        self.assertFalse(self.second.is_verified)

    def test_a_manager_cannot_approve_outside_their_categories(self):
        self.decide(self.manager, 'annual', row_verify=self.foreign.id)
        self.decide(self.manager, 'annual', action='verify', ids=[self.foreign.id])
        self.decide(self.manager, 'annual', action='verify', everything='1')
        self.foreign.refresh_from_db()
        self.assertFalse(self.foreign.is_verified)
        self.decide(self.other_manager, 'annual', row_verify=self.foreign.id)
        self.foreign.refresh_from_db()
        self.assertTrue(self.foreign.is_verified)

    def test_sending_back_clears_the_value_and_takes_it_off_the_queue(self):
        self.decide(self.manager, 'month', row_reject=self.waiting.id)
        self.waiting.refresh_from_db()
        self.assertIsNone(self.waiting.performance)
        self.assertFalse(self.waiting.is_verified)
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(reverse('verification_dashboard')).context['waiting'], 1)

    def test_approve_all_takes_the_whole_queue_of_that_kind(self):
        self.decide(self.manager, 'month', action='verify', everything='1')
        self.assertEqual(MonthData.objects.filter(is_verified=True).count(), 2)
        self.foreign.refresh_from_db()
        self.assertFalse(self.foreign.is_verified)

    def test_everything_never_sends_the_whole_queue_back(self):
        self.decide(self.manager, 'month', action='reject', everything='1')
        self.assertEqual(MonthData.objects.filter(performance__isnull=False).count(), 2)

    def test_a_new_indicator_can_be_approved_but_not_sent_back(self):
        draft = Indicator.objects.create(title_ENG='Food inflation', code='PR-09', is_verified=False)
        draft.for_category.add(self.prices)
        self.decide(self.manager, 'indicator', row_reject=draft.id)
        draft.refresh_from_db()
        self.assertFalse(draft.is_verified)
        self.decide(self.manager, 'indicator', row_verify=draft.id)
        draft.refresh_from_db()
        self.assertTrue(draft.is_verified)

    def test_an_unknown_kind_is_not_found_and_the_way_back_stays_on_this_site(self):
        self.assertEqual(self.decide(self.manager, 'passwords', row_verify=1).status_code, 404)
        response = self.decide(self.manager, 'month', row_verify=self.waiting.id, next='https://example.com/elsewhere')
        self.assertEqual(response['Location'], reverse('verification_dashboard'))


@override_settings(MEDIA_ROOT=MEDIA)
class FileArchive(Register):
    def document(self, title, category, **extra):
        return Document.objects.create(
            title_ENG=title, title_AMH=title, category=category, topic=category.topic if category else None,
            file=SimpleUploadedFile(f'{title}.txt', b'report'), **extra,
        )

    def fields(self, title, category, **extra):
        return {'title_ENG': title, 'title_AMH': title, 'category': category.id, 'file_type': 'document', 'file': SimpleUploadedFile('report.txt', b'report'), **extra}

    def add(self, user, title, category, **extra):
        self.client.force_login(user)
        return self.client.post(reverse('add_document'), self.fields(title, category, **extra), **MODAL)

    def test_roleless_accounts_cannot_file_documents(self):
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse('add_document')).status_code, 403)
        self.assertEqual(self.add(self.outsider, 'Leak', self.prices).status_code, 403)
        self.assertFalse(Document.objects.exists())

    def test_an_importers_document_waits_to_be_verified(self):
        self.assertEqual(self.add(self.importer, 'Price survey', self.prices, is_verified='on').status_code, 200)
        self.assertFalse(Document.objects.get().is_verified)

    def test_a_manager_files_only_under_their_own_categories(self):
        self.assertEqual(self.add(self.manager, 'Price bulletin', self.prices, is_verified='on').status_code, 200)
        document = Document.objects.get()
        self.assertTrue(document.is_verified)
        self.assertEqual(document.topic, self.prices.topic)             # filled in from the category
        self.assertEqual(self.add(self.manager, 'Health bulletin', self.health).status_code, 422)
        self.assertEqual(Document.objects.count(), 1)

    def test_an_administrator_files_anywhere(self):
        self.assertEqual(self.add(self.admin, 'Health bulletin', self.health).status_code, 200)
        self.assertEqual(Document.objects.get().category, self.health)

    def test_editing_is_held_to_the_same_categories(self):
        theirs, mine = self.document('Health report', self.health), self.document('Price report', self.prices)
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(reverse('edit_document', args=[theirs.id])).status_code, 403)
        self.assertEqual(self.client.post(reverse('edit_document', args=[theirs.id]), {'title_ENG': 'Taken'}).status_code, 403)
        response = self.client.post(reverse('edit_document', args=[mine.id]), {'title_ENG': 'Price report 2019', 'title_AMH': 'x', 'category': self.prices.id, 'file_type': 'document'}, **MODAL)
        self.assertEqual(response.status_code, 200)
        mine.refresh_from_db()
        theirs.refresh_from_db()
        self.assertEqual((mine.title_ENG, theirs.title_ENG), ('Price report 2019', 'Health report'))

    def test_an_importer_cannot_mark_their_own_document_verified_by_editing_it(self):
        document = self.document('Price survey', self.prices, is_verified=False)
        self.client.force_login(self.importer)
        self.client.post(reverse('edit_document', args=[document.id]), {'title_ENG': 'Price survey', 'title_AMH': 'x', 'category': self.prices.id, 'file_type': 'document', 'is_verified': 'on'}, **MODAL)
        document.refresh_from_db()
        self.assertFalse(document.is_verified)

    def test_the_list_shows_people_only_their_categories(self):
        self.document('Health report', self.health)
        self.document('Price report', self.prices)
        self.document('Loose paper', None)
        self.client.force_login(self.manager)
        self.assertEqual([d.title_ENG for d in self.client.get(reverse('data_documents')).context['documents']], ['Price report'])
        self.client.force_login(self.admin)
        self.assertEqual(len(self.client.get(reverse('data_documents')).context['documents']), 3)

    def test_deleting_is_for_managers_and_administrators(self):
        document = self.document('Price report', self.prices)
        for person in (self.outsider, self.importer):
            self.client.force_login(person)
            self.assertEqual(self.client.get(reverse('delete_document', args=[document.id])).status_code, 403, person.username)
        self.assertTrue(Document.objects.filter(id=document.id).exists())
        self.client.force_login(self.admin)
        self.client.get(reverse('delete_document', args=[document.id]))
        self.assertFalse(Document.objects.filter(id=document.id).exists())
