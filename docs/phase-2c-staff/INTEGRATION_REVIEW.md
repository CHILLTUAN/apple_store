# Integration review — Staff UI, revision 2

Baseline backend: `816e6833bec7d2383a8e22b07e5657cac4fe1485` (from supplied Git archive). UI source: Google AI Studio, originally based on `7741cf8`. Apply this revised patch rather than the original Staff ZIP.

## Changes to match Phase 2A

- `orders.html`: preserve `expected_status` and CSRF in each of the five status-update form variants. Retain existing transition actions and server-provided options; no changes to the backend state machine.
- `product_form.html`: send `original_stock` only for edits, matching the baseline's form. Describe physical stock, including reserved units; retain all existing inputs.
- `dashboard.html`, `reports.html`: count non-cancelled orders for operational counts; label revenue and product sales as delivered-order figures grouped by order date, not actual money collected.
- `products.html`: stock displayed by `get_admin_products` is physical stock, not available stock; label filters and badges accordingly.
- `invoice.html`: total is order value, not evidence of payment received; no claim of authorized retail status.
- Product/category preview forms: avoid empty image src; describe the 10 MiB request limit.
- `staff.js`: preserve submitter name/value; do not lock a cancelled confirmation; reset locks and temporary hidden inputs on bfcache restore.
- `staff.css`: preserve native hidden state for filter/drawer elements.
- `test_staff_ui.py`: add assertions for concurrency inputs and delivered-order labels. Original UI assertions retained.

## Verification performed in ChatGPT environment

- All 11 Staff templates parsed using Jinja2.
- All literal url_for endpoints checked against route definitions in the supplied backend (static analysis, not Flask URL routing).
- All 9 Staff screens rendered with StrictUndefined and synthetic fixture data. No database connection.
- All POST forms contained CSRF in the tested fixtures. Five status update forms contained the correct expected_status; product edit included original_stock, create excluded it.
- Python syntax compilation and `node --check` succeeded.
- Attempted Chromium verification; navigation was blocked by environment policy (`ERR_BLOCKED_BY_ADMINISTRATOR`). Browser behavior and appearance are NOT verified.
- Flask/SQL Server integration and the new Staff unittest suite were NOT run here (Flask/pyodbc unavailable). The previously reported 85/85 + 12/12 applies only to Phase 2A before this patch.

## Apply and verify

Apply only these patch files on an integration branch that already contains `816e683`; or commit on a dedicated Staff branch and carefully merge while preserving backend contract fields. Do not overwrite the entire repository or alter database/schema. Review changed paths before staging. Keep original backend implementation intact. Run full unittest, SQL Server integration on isolated database, and real Chromium checks for Customer, Admin, Staff. Test approve/cancel/complete, stale stock edits, stale order statuses, filtering, double-submit, mobile navigation, invoice print preview, and reports. Check actual payment status separately. Do not call this release ready until these pass.
