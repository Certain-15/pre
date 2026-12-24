# python-weo_preflight_checker

A Django 5.2 + DRF API that compares a job's spec file with its artwork and reports the issues. A person makes the final decision. PostgreSQL, Redis, Celery. Settings live in `config/settings/` (picked by `DJANGO_ENV`), shared code in `apps/base/`, one app per module in `apps/`.

These rules are not optional. Read them before writing any code.

## 1. Everything goes through the service layer

- All business logic, checks, database writes and filters live in a service class in `services.py`, built on `BaseService`.
- API views, Django admin, Celery tasks, middleware and signals only call a service. They hold no logic of their own.
- Only a service (or a model's manager) may call `save()`, `create()`, `update()` or `delete()`. `apps/base/checks.py` stops the project from starting if any other file does. Never work around it: move the write into a service.
- Filters and search are done only in the service, with `FILTER_FIELDS`, `SEARCH_FIELDS` and `apply_filters()`. Never filter in a view, a serializer or the admin.
- No `utils.py` and no loose helper functions. Logic is a method of the service that needs it.
- Models hold fields, `Meta` and `__str__` only. No logic.

## 2. Views, serializers and URLs

- Every API view is a `CustomAPIView`: one class per URL, with `get`, `post` or `patch` methods.
- A view reads the request, checks it with a serializer, passes named values to one service, and answers with `SuccessResponse` or `PaginatedResponse`. Nothing else answers an API. A view never builds an error: it raises.
- Every view method has `@swagger_auto_schema` with its serializer and every error code it can answer.
- Serializers are plain `serializers.Serializer`. They only list the fields and their types, for reading the request and for the API docs. No rules, no `validate_` methods, no database work.
- A list has its own `<Model>ListFilterSerializer`, used with `partial=True`.
- URLs are `path()` lines, each with a name.
- Never use `ModelSerializer`, ViewSets, routers or DRF filter backends.

## 3. Admin and tasks

- Every admin page extends `ServiceAdmin` from `apps/base/admin.py`. It sets `service`, `get_queryset` (the service's list method), `perform_create` and `perform_update` (the service's create and update). Search and side filters come from the service's `SEARCH_FIELDS` and `FILTER_FIELDS` by themselves. No delete.
- An admin form is a `ModelForm` that lists the fields. Its checks call the service in `clean()`, and its dropdown rows come from the service.
- A task is `@shared_task(base=BaseTask)`. It takes an ID, calls one service method, and is safe to run twice.

## 4. Database: no N+1, no queries in a loop

- Never hit the database inside a loop: no `.get()`, `.filter()`, `.save()`, `.create()`, `.count()` or related field read per row.
- A list reads its related rows in the same query: `select_related` for a ForeignKey, `prefetch_related` for many rows, in the service's list method. The admin list uses that same method, so it is joined too.
- Many writes at once use `bulk_create`, `bulk_update` or `queryset.update()`.
- An update saves only what changed: `BaseService.save_changes()` or `update_fields`.
- Every list method has a test that counts its queries with `assertNumQueries`. Every admin page has a test that its list runs the same queries for 2 rows and for 20.
- `?pagination=false` only on short lists (dropdowns): `PaginatedResponse(..., allow_all_rows=True)` and `ALL_ROWS_PARAMETER` in its API docs. Every other list stays paged.
- A table that grows every day and is read by date gets an index on `created_at`.

## 5. Models

- Every model extends `BaseModel` (UUID id, times, soft delete).
- `class Meta(BaseModel.Meta):` and no repeated `ordering`. Set `ordering` only when a table needs another order.
- Every field has a `verbose_name` and a `help_text`.
- Fixed lists are `ChoiceEnum` classes in `choices.py`. Code uses `JobStatus.get_value("OPEN")`, never the plain text.
- A unique rule is a model constraint with `violation_error_message` and `violation_error_code`.

## 6. Errors

- A business rule is broken: `raise CustomException(message, code="snake_case_code")` (400).
- A field value is wrong: `raise ValidationError({"field": ["message"]})` (422).
- An outside service is down: `raise ExternalServiceError(...)` (503, retried by `BaseTask`).
- Never catch a bug to hide it. The error handler hides server errors from the user in production (`SHOW_ERROR_DETAILS`).

## 7. DRY, consistent, professional

- Write a thing once. If two places need the same logic, it is one service method, or it goes in `apps/base` when every module needs it.
- One way of doing each thing. Before writing new code, read how the same thing is already done in `apps/base` and the other modules, and do it the same way. No new styles, no one-off patterns.
- Names are full, professional English words. No abbreviations, no `data2`, no `helper`, `util` or `misc` names.

| Thing | Name it like this | Example |
|---|---|---|
| View | `<Model><Action>View` | `CompanyListCreateView`, `ArtworkSendBackView` |
| Serializer | `<Model>Serializer`, `<Model>ListFilterSerializer`, `<Model>SummarySerializer` | `JobListFilterSerializer` |
| Service | `<Model>Service` | `JobService` |
| Service method | `get_<x>`, `list_<xs>`, `create_<x>`, `update_<x>`, or a verb for an action | `list_jobs`, `send_back` |
| Private check in a service | `_validate_<x>`, `_raise_unless_<x>` | `_raise_unless_checked` |
| Task | `<verb>_<noun>_task` | `run_checks_task` |
| Fixed list | `<Thing>Status`, `<Thing>Kind` and the like | `JobStatus`, `CompanyKind` |
| URL path, URL name | plural kebab-case, `<model>-<action>` | `spec-files/`, `company-list` |
| Error code | snake_case | `company_name_taken` |

- This is a new project: no names, comments or references to other projects anywhere in the code.

## 8. Never say "done" before checking

Run these, and only then say it is done:

```bash
python manage.py check
python manage.py makemigrations --check
python manage.py test
black --check .
```

Then say exactly what was run, what it showed, and what was not checked.

## 9. Git

- Work on `development`. A commit message is short and ends with its Jira key, for example `add company list api WEO-200`.
- No AI name and no `Co-Authored-By` line in commits.
- Never commit `.env`.
