# Laboratory module

The lab module is available under `/lab/`. It uses the existing authenticated Django session and CSRF protection.

## Workflow

1. A doctor requests one or more catalog tests from the appointment details page. Reception can also create a walk-in order for a registered patient.
2. The order starts as `PENDING_PAYMENT`. Reception confirms payment from the pending lab queue.
3. A lab technician marks the sample collected, records one result per test, and completes the order. The ordering doctor and receptionists with email addresses are notified when completion email delivery succeeds.
4. Appointment details show the current order status and results and refresh them periodically.

## JSON endpoints

All endpoints require an authenticated session. POST requests require a CSRF token when using cookie/session authentication.

| Method and path | Purpose |
| --- | --- |
| `GET /lab/api/catalog/?q=...&category=...` | Search tests by name/code and filter by category |
| `POST /lab/api/catalog/` | Add a catalog test (laboratory technicians/admins only) |
| `POST /lab/api/orders/` | Create an appointment order (`appointment_id`, `test_ids`, optional `notes`) or a reception walk-in (`patient_id`, `test_ids`, optional `notes`) |
| `GET /lab/api/orders/<id>/` | Read order status, items, and results |
| `POST /lab/api/orders/<id>/status/` | Transition to `PAID`, `SAMPLE_COLLECTED`, `IN_PROGRESS`, `COMPLETED`, or `CANCELLED`, subject to role and workflow checks |
| `POST /lab/api/items/<id>/result/` | Record or update `result_value`, `abnormal_flag`, and optional `technician_notes` |

Example appointment-order body:

```json
{
  "appointment_id": 12,
  "test_ids": [3, 5],
  "notes": "Fasting sample"
}
```

Walk-in orders have no appointment or ordering user and can only be created by reception. Catalog tests are managed from the technician's **Test Catalog** page or Django admin.
