# python-weo_preflight_checker (WEO-NEW)

A web app that reads a job's spec file and its artwork, compares them, and shows any issues. A person reviews the results and makes the final decision. The app reports problems; it never approves artwork by itself.

## Project structure

```
python-weo_preflight_checker/
├── apps/
│   ├── base/             shared code, no tables
│   ├── authentication/   login with an emailed code, users, passwords
│   ├── companies/        companies we work for
│   ├── jobs/             later: module 4
│   ├── preflight/        later: module 5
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
