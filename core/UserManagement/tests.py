"""The older user-management endpoints: none of them may answer someone who is not signed in, and the ones
that list people or approve work answer only the roles they are for.

Run from core/:  python manage.py test UserManagement
"""
from django.test import TestCase
from django.urls import reverse

from Base.models import Category, Indicator, Topic
from UserManagement.models import CategoryAssignment, CustomUser, IndicatorSubmission


def make_user(name, **flags):
    return CustomUser.objects.create_user(username=name, email=f'{name}@example.test', password='x', first_name=name.title(), last_name='Test', **flags)


class OlderEndpoints(TestCase):
    @classmethod
    def setUpTestData(cls):
        topic = Topic.objects.create(title_ENG='Economy', title_AMH='Economy')
        cls.prices = Category.objects.create(name_ENG='Prices', name_AMH='Prices', code='PR', topic=topic)
        cls.health = Category.objects.create(name_ENG='Health', name_AMH='Health', code='HE', topic=topic)
        cls.admin = make_user('admin', is_superuser=True, is_staff=True)
        cls.manager = make_user('manager', is_category_manager=True)
        cls.other_manager = make_user('othermanager', is_category_manager=True)
        cls.importer = make_user('importer', is_importer=True, manager=cls.manager)
        cls.foreign_importer = make_user('foreignimporter', is_importer=True, manager=cls.other_manager)
        cls.outsider = make_user('outsider')
        CategoryAssignment.objects.create(manager=cls.manager, category=cls.prices)
        cls.assignment = CategoryAssignment.objects.create(manager=cls.other_manager, category=cls.health)
        indicator = Indicator.objects.create(title_ENG='Under-five mortality', code='HE-01')
        indicator.for_category.add(cls.health)
        cls.foreign_submission = IndicatorSubmission.objects.create(indicator=indicator, submitted_by=cls.foreign_importer)

    def test_nothing_answers_a_visitor_who_is_not_signed_in(self):
        for name in ('users_list_api', 'user_management_stats_api', 'category_assignments_api', 'unassigned_categories_api',
                     'indicator_submissions_api', 'data_submissions_api', 'recent_submissions_api', 'indicators_list_api'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)
        for name in ('approve_submission_api', 'approve_all_submissions_api', 'decline_submission_api', 'create_importer_api'):
            self.assertEqual(self.client.post(reverse(name), {'type': 'indicator', 'id': self.foreign_submission.id}).status_code, 403, name)
        self.foreign_submission.refresh_from_db()
        self.assertEqual(self.foreign_submission.status, 'pending')

    def test_the_user_list_is_for_managers_and_administrators(self):
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse('users_list_api')).status_code, 403)
        self.assertEqual(self.client.get(reverse('users_list')).status_code, 403)
        self.client.force_login(self.manager)
        emails = {row['email'] for row in self.client.get(reverse('users_list_api')).json()['results']}
        self.assertEqual(emails, {self.manager.email, self.importer.email})
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('users_list_api')).json()['pagination']['total_count'], CustomUser.objects.count())

    def test_a_manager_cannot_review_another_managers_submissions(self):
        self.client.force_login(self.manager)
        response = self.client.post(reverse('approve_submission_api'), {'type': 'indicator', 'id': self.foreign_submission.id})
        self.assertEqual(response.status_code, 403)
        self.client.force_login(self.other_manager)
        self.assertEqual(self.client.post(reverse('approve_submission_api'), {'type': 'indicator', 'id': self.foreign_submission.id}).status_code, 200)
        self.foreign_submission.refresh_from_db()
        self.assertEqual(self.foreign_submission.status, 'approved')

    def test_only_administrators_change_category_assignments(self):
        self.client.force_login(self.manager)
        self.assertEqual(self.client.delete(reverse('delete_category_assignment_api', args=[self.assignment.id])).status_code, 403)
        self.assertEqual(self.client.post(reverse('create_category_assignment_api'), {'manager_id': self.manager.id, 'category_id': self.health.id}).status_code, 403)
        self.assertTrue(CategoryAssignment.objects.filter(id=self.assignment.id).exists())

    def test_only_a_superuser_changes_a_superuser(self):
        staff = make_user('staff', is_staff=True)
        self.client.force_login(staff)
        response = self.client.post(reverse('update_user_api', args=[self.admin.id]), {'password': 'taken-over-123'})
        self.assertEqual(response.status_code, 403)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password('x'))
