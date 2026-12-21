# python-weo_preflight_checker (WEO-NEW)

A web app that reads a job's spec file and its artwork, compares them, and shows any issues. A person reviews the results and makes the final decision. The app reports problems; it never approves artwork by itself.

## Project structure

```
python-weo_preflight_checker/
├── apps/
│   ├── base/             shared code, no tables
│   ├── authentication/   later: module 2
│   ├── companies/        later: module 3
│   ├── jobs/             later: module 4
│   ├── preflight/        later: module 5
│   ├── notifications/    later: module 6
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
apps/base/tests.py         tests for the files above
```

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

Do not run `migrate` yet. The first migration comes with module 2 (authentication), because our own `User` must exist before it.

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
