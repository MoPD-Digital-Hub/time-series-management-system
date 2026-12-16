# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

**Primary: focal persons in sector institutions.** Staff in other ministries and agencies who submit their own institution's indicator values to the ministry, period by period, for verification. They work on office computers over government networks. (Confirmed by the product owner, 16 December 2026.)

Other audiences, present in the code but not confirmed as priorities:

- Ministry data staff: category managers and data importers who define indicators, enter values and verify submissions.
- Project managers and climate users, each with their own area of the system.
- Leadership and planners who read dashboards and performance against target.
- The public, through the data portal, and mobile app users through the mobile API.

## Product Purpose

The Time Series Management System (TSMS) is the ministry's single source of truth for national indicators: one verified record of every indicator and its values, so that reports, dashboards, the public data portal and the mobile app all quote the same numbers. (Main job confirmed by the product owner, 16 December 2026.)

Success means a value is entered once, verified once, and then read everywhere from that one record.

## Positioning

One verified record, fed by the institutions that own the numbers. A spreadsheet or a statistics website can hold figures; TSMS holds the figure that has been submitted by its source institution and verified by the ministry, and every downstream view reads that same record.

## Operating Context

- Sector focal persons submit indicator values; ministry category managers verify them. Submissions and verification are tracked per indicator and per data value.
- Data is organised as topic, category, indicator (with parent and child indicators), and values per period.
- Values are recorded as performance and target, at annual, quarterly, monthly, weekly and daily frequency. An indicator can carry a different measurement unit for annual, quarterly and monthly values.
- Category managers and importers see only the categories assigned to them.
- Bulk work happens through Excel and CSV import and export.
- Statistics are also synchronised from the MESOB platform by a scheduled job.
- Offices use slow government networks and modest computers.

## Capabilities and Constraints

Confirmed constraints (product owner, 16 December 2026):

- **Ethiopian calendar first.** Years, quarters and months are shown and entered in the Ethiopian calendar and fiscal year; Gregorian is secondary.
- **Low bandwidth and older PCs.** Pages must stay fast and usable on slow networks and modest office computers.

Capabilities in the code today:

- Indicator management, data entry by period, data explorer, dashboards, document management, project initiatives, trending indicators, a public data portal and a REST API for the mobile app.
- Roles: superuser, category manager, data importer, project manager, climate user.
- Sign-in is by email and password only. Single sign-on through MoPD Auth was removed on 16 December 2026.
- Edit history is recorded through an audit log.
- Stack: Django 4.2, Django REST framework, server-rendered templates with Bootstrap and Tailwind utility classes, Chart.js, SQLite in development.

Undecided or unconfirmed:

- English and Amharic: indicator and category names have fields for both, but whether the whole interface must work in both languages was not confirmed as a requirement.
- Verification before publication: values and indicators carry a verified flag, but a rule that nothing unverified may reach dashboards, the portal or the mobile app was not confirmed as a requirement.
- The ministry's name in the interface: the sign-in page still carries the Ministry of Planning and Development mark. Whether the system is rebranded to the Ministry of National Strategy is not decided.

## Evidence on Hand

- The repository's `README.md` describes features, structure and API endpoints.
- Excel format templates in `core/static/sample_excel/` (indicator, topic and year formats).
- No real data ships with the repository. The local development database holds made-up sample indicators and values only; none of it may be presented as real statistics.
- No user research, usage figures or testimonials are on hand. Future work must not invent them.

## Product Principles

1. **One number, one place.** Every view reads the same verified record; nothing keeps its own copy of a value.
2. **The source institution owns the entry.** The people who produce a figure submit it; the ministry verifies rather than retypes.
3. **Ethiopian time is the default.** Periods are thought of, entered and read in the Ethiopian calendar first.
4. **Light enough for any office.** A slow connection or an old computer must not stop someone from submitting on time.
5. **Routine work should be quick.** Submitting this period's values is the most repeated task and deserves the shortest path.
