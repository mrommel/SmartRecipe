# AGENTS.md

SmartRecipe is a personal recipe database: a single-app Django 6 project (Python 3.12, SQLite) with a small public site and PDF recipe-book export. The Django admin (`/admin/data/...`) is the primary data-entry UI.

> **Ticket system (opencode):** Use the `smarttracking` MCP server (configured in `opencode.json`, service at `http://127.0.0.1:8092`) for all ticketing. Always use project key **SRC** (SmartRecipe) when creating or referencing tickets.

## Layout
- `smartrecipe/` — project package (settings, root urls, wsgi)
- `data/` — the only app: models, views, admin, templates, static, media, migrations, management commands
- `data/forms.py` — **all custom ModelAdmin classes live here** (not in `admin.py`); `data/admin.py` only registers them
- `data/templates/data/` — public pages; `data/templates/base.html` is a legacy layout copied from essen-und-trinken.de with many dead links — don't "fix" them
- `data/media/` — user uploads (`MEDIA_ROOT` is the `data/` dir itself); images must be named `<pk>.jpg|png` under `media/recipes/`, `media/ingredients/`, `media/category/`

## Commands
- `make run` — dev server on port **8083** (PDF export hardcodes 8083 in `data/views.py::export`; `start.sh` uses 8023 and breaks export)
- `make tests` — `python -m unittest` (test suite is an empty stub in `data/tests.py`)
- `make makemigrations` — the `sqlmigrate data 0027` line is hardcoded; update the number after each new migration
- `make check_media_assets` — renames/moves images to the `<pk>.jpg` convention; run after bulk image uploads
- `make pylint` — lints only the `data` package
- `make createsuperuser` — admin login is required for data entry

## Key patterns
- **PDF export**: `data/views.py::export` uses **WeasyPrint** to render HTML+CSS directly to PDF (no external Prince binary needed). The template `data/templates/data/recipes_export.html` is standard HTML5 (not XSL-FO), and `data/static/data/style_print.css` provides WeasyPrint-compatible page layouts, headers/footers, and page-break rules. Export URL: `/data/export/<book_id>/recipes/`.
- **Recipe steps are fixed columns** `step0`–`step9` on `Recipe` (no dynamic step model); `Recipe.steps()` skips empty ones.
- **Categories are a self-referencing tree** (`RecipeCategory.parentRecipeCategory`); `is_country=True` marks country-flag categories (flag image in `media/category/`).
- **Ingredient amounts**: `RecipeIngredientRelation.amount` + single-letter `amount_type` code (K/G/L/M/T/E/S/…); display logic in `quantity()` is German.
- **i18n**: default `de-de`; translations in `data/locale/de/LC_MESSAGES/django.po` — recompile with `manage.py compilemessages` after editing.
- **Logging**: three file loggers — `debug.log` (data.models), `django.log` (django), `forms.log` (data.forms).
- **Legacy code**: `__unicode__` methods, `allow_tags` attributes, commented-out DRF code in `data/serializers.py` and `smartrecipe/settings.py` — leave as-is unless asked.
- Custom `{% define %}` template tag (`data/templatetags/define_action.py`) is used in the export template to track the current ingredient part.
- `data/utils.py` provides tqdm progress-bar helpers used by management commands.

## REST API (SRC-136)
- **Base URL**: `/data/api/v1/` (registered via `DefaultRouter` in `data/urls.py`)
- **Auth**: `DjangoModelPermissions` — users need explicit model-level permissions; use superusers in tests.
- **Pagination**: `PageNumberPagination` with `PAGE_SIZE=20` (configured in `smartrecipe/settings.py`).
- **Filtering**: `django-filter` backends; filter classes in `data/filters.py` (e.g. `RecipeFilter`, `IngredientFilter`).
- **Serializers**: DRF `ModelSerializer` subclasses in `data/serializers.py`; model methods like `number_of_recipes` use `SerializerMethodField`.
- **ViewSets**: DRF `ModelViewSet` subclasses in `data/views.py` with custom actions (`ingredients`, `categories`, `by_ingredient`, `recipes`, `tree`).
- **Error handling**: custom exception handler in `data/exceptions.py` returns `status_code` in JSON responses.
- **Model relation helpers**: `Recipe.categories()`, `Recipe.ingredients()`, `Recipe.topics()`, `Recipe.steps()`, `Recipe.countries()` return relation objects; `RecipeBook.recipes()`, `RecipeCategory.recipes()`, `RecipeTopic.recipes()` return lists of `Recipe` objects.
- **Related field names**: Django auto-generates `recipecategoryrelation`, `recipeingredientrelation`, `recipetopicrelation`, `recipebookreciperelation` as reverse relation names — use these for ORM lookups, not the model method names.
