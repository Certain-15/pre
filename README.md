# python-weo_preflight_checker (WEO-NEW)

A web app that reads a job's spec file and its artwork, compares them, and shows any issues. A person reviews the results and makes the final decision. The app reports problems; it never approves artwork by itself.

## Project structure

```
python-weo_preflight_checker/
├── apps/
│   ├── base/             shared code, no tables
│   ├── authentication/   login with an emailed code, users, passwords
│   ├── companies/        companies we work for
│   ├── jobs/             jobs, spec files, artwork slots and artworks
│   ├── preflight/        pass marks, check runs and results (Part 1: dummy data)
│   ├── notifications/    the emails; its tables come later: module 6
│   └── logs/             later: module 7
├── config/
│   ├── settings/
│   │   ├── __init__.py      picks the file named by DJANGO_ENV
│   │   ├── base.py          shared by all environments
│   │   ├── development.py
│   │   ├── staging.py
│   │   └── production.py
│   ├── __init__.py       loads Celery
│   ├── celery.py
│   ├── urls.py
│   ├── asgi.py
│   └── wsgi.py
├── .env                  your own values, never in git
├── .env.example
├── .gitignore
├── manage.py
└── requirements.txt
```

Every module has the same files: models, choices, services, serializers, views, urls, permissions, tasks, admin, forms and tests. Every rule lives in the service layer.

## Base module

The shared code that every module stands on:

```
apps/base/apps.py          registers the app
apps/base/managers.py      hides soft-deleted rows
apps/base/models.py        BaseModel: id, times, soft delete
apps/base/choices.py       ChoiceEnum: roles, statuses, kinds
apps/base/services.py      BaseService: filters and updates
apps/base/views.py         CustomAPIView: parent of every view
apps/base/pagination.py    pages for every list
apps/base/responses.py     our three answers
apps/base/exceptions.py    our errors and the error handler
apps/base/tasks.py         BaseTask: when to try again
apps/base/api_client.py    ApiClient: calls to outside services
apps/base/storage.py       FileStorage: upload link, worker download
apps/base/checks.py        only services may write to the database
apps/base/tests/           tests for the files above
```

## Authentication module

Every login has two steps: the password, then a 6-digit code sent by email. This is the same for the API, Django admin and the API docs. Only `services.py` holds the rules.

| Role | API | API docs | Django admin |
| --- | --- | --- | --- |
| Admin | yes | yes | only if also a superuser |
| Project Manager | yes | no | no |
| Contractor | yes | no | no |

| Method | URL, under `/api/v1/auth/` | What it does |
| --- | --- | --- |
| POST | `login/` | Check the password, email the code |
| POST | `login/verify-otp/` | Check the code, return the tokens and the user |
| POST | `token/refresh/` | Get a new access token |
| POST | `reset-password/` | Email a reset code |
| POST | `reset-password/verify-otp/` | Check the reset code, save the new password |
| POST | `change-password/` | Change your own password |
| GET, POST | `users/` | List the users, create a user |
| PATCH | `users/<id>/` | Edit a user |

## Notifications module

Only the part that authentication needs: `NotificationService` and the login code, reset code and new user emails. Its tables come later, with module 6.

## Companies module

Keeps the companies we work for (`Company`, with `CompanyKind` currently supporting `client`). Company names are unique in any letter case (`company_name_taken`), enforced by the database constraint. All reads and writes go through `CompanyService`, and Django admin uses `ServiceAdmin`.

| Role | Access |
| --- | --- |
| Admin | yes |
| Project Manager | yes |
| Contractor | no |

| Method | URL, under `/api/v1/` | What it does |
| --- | --- | --- |
| GET | `companies/` | List companies (`?search=`, `?kind=`, `?limit=`, `?offset=`, `?pagination=false`) |
| POST | `companies/` | Create a company |
| PATCH | `companies/<id>/` | Edit a company |

## Jobs module

Manages the workflow from job creation to artwork approval: `Job`, `SpecFile`, `ArtworkSlot` and `Artwork`. Large files upload straight to S3 using presigned links from `FileStorage`, and background tasks (`read_spec_file_task`, `run_checks_task`) run via Celery. Contractors see only their assigned jobs and artworks (other IDs return `404`).

Module 5 (`PreflightService`) is active with dummy data. Integration calls to module 6 (`NotificationService.notify`) remain commented under `# MODULE 6` markers until that module is built.

| Method | URL, under `/api/v1/` | What it does |
| --- | --- | --- |
| GET, POST | `jobs/` | List jobs (`?search=`, `?company_id=`, `?contractor_id=`, `?status=`), create a job |
| GET, PATCH | `jobs/<id>/` | View or edit a job |
| GET, POST | `jobs/<id>/spec-files/` | List spec files, request an upload link |
| POST | `spec-files/<id>/uploaded/` | Confirm S3 upload and start reading |
| POST | `spec-files/<id>/confirm/` | Confirm a read spec file and create artwork slots |
| GET, POST | `artwork-slots/<id>/artworks/` | List artworks, request an upload link for the next version |
| GET | `artworks/<id>/` | View an artwork with `latest_run` |
| POST | `artworks/<id>/uploaded/` | Confirm S3 upload and start checks |
| POST | `artworks/<id>/approve/` | Approve a checked artwork |
| POST | `artworks/<id>/send-back/` | Send a checked artwork back with a comment |

## Preflight module

Stores pass marks (`Rule`), check runs (`CheckRun`) and check results (`CheckResult`) for the 18 artwork checks (`CheckCode`, `CheckLevel`), plus `ReadMethod`. **Part 1** returns dummy check results and spec values from `apps/preflight/dummy_data.py` so frontend work can start; Part 2 will replace them with real file reading.

| Method | URL, under `/api/v1/` | Who | What it does |
| --- | --- | --- | --- |
| GET | `preflight/rules/` | Admin | Read the pass marks |
| PATCH | `preflight/rules/` | Admin | Update the pass marks (must be greater than `0`) |

## Local setup

You need Python 3.12, PostgreSQL and Redis.

```bash
python3.12 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

cp .env.example .env   # then put in your own values; DJANGO_ENV=development

# --createdb: the tests make their own database and remove it
createuser preflight --createdb --pwprompt
createdb preflight --owner preflight
```

```bash
python manage.py migrate
python manage.py createsuperuser   # the first admin
```

In development the login code is printed in the terminal, not emailed.

## Run it

```bash
python manage.py runserver            # API docs at /api/docs/
celery -A config worker -l info       # background tasks
```

## Before you push

```bash
python manage.py check
python manage.py test
black --check .
```

## Branches

- `development`: active work
- `main`: default branch
