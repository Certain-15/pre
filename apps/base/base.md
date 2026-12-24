# Shared base module

The base module holds the shared code every module is built on. It has no tables of its own. It gives the `BaseModel` with soft delete, the service, view and admin parents, our three API answers, the error handler, paging, the task base with retries, and the clients for file storage and outside services.

## Main components

| File | Responsibility |
| --- | --- |
| `models.py` | `BaseModel`: UUID id, times and soft delete, newest first |
| `managers.py` | `objects` for rows not deleted, `all_objects` for every row |
| `choices.py` | `ChoiceEnum`, the parent of every fixed list |
| `services.py` | `BaseService`: the search and filters of every list, and `save_changes` |
| `views.py` | `CustomAPIView`, the parent of every API view |
| `responses.py` | `SuccessResponse`, `PaginatedResponse` and `ErrorResponse`, on `BaseResponse` |
| `exceptions.py` | `CustomException`, `ExternalServiceError` and the error handler |
| `pagination.py` | Limit and offset paging. `?pagination=false` only on short lists |
| `admin.py` | `ServiceAdmin`: a Django admin page that does everything through its service |
| `tasks.py` | `BaseTask`: the Celery task base, with retries when an outside service is down |
| `checks.py` | Stops the project from starting if code outside a service writes to the database |
| `api_client.py` | `ApiClient`: calls to outside services |
| `storage.py` | `FileStorage`: upload links and downloads for the private files bucket |
| `tests/` | The tests of this module, with a test-only model in `support.py` |

## BaseModel schema

| Field | Type | Behavior |
| --- | --- | --- |
| `id` | UUIDField | Primary key, made with `uuid.uuid4`, not editable |
| `created_at` | DateTimeField | Set when the row is created |
| `modified_at` | DateTimeField | Set on every save |
| `is_deleted` | BooleanField | `False` by default |
| `deleted_at` | DateTimeField, nullable | When the row was soft deleted |
| `restored_at` | DateTimeField, nullable | When the row was brought back |

`BaseModel` is abstract: Django makes no table for it, and every model is built on it. A model's `Meta` builds on `BaseModel.Meta`, so every table is newest first unless it sets its own `ordering`.
`objects` returns only rows that are not deleted, and `all_objects` returns every row. `delete()` soft deletes, `hard_delete()` deletes for good, and `restore()` brings a row back.

## Choice helper

`ChoiceEnum`, built on `Enum`, is the parent of every fixed list. Code asks it for a value with `get_value("NAME")` and never types the plain text.

## API conventions

Every API view is a `CustomAPIView` and answers only with `SuccessResponse` or `PaginatedResponse`. Views and services raise; the error handler answers with `ErrorResponse`. In production an error on our side is never shown to the user: they get a fixed message, and the real error goes to the log. The settings set the error handler and the paging.
