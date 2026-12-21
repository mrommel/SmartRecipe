<div align="center">

<h1><a href="data/static/data/images/favicon.ico"><img src="data/static/data/images/favicon-readme.png" width="40" height="40" alt="SmartRecipe S favicon"></a> SmartRecipe</h1>

A personal recipe database built with Django — featuring a public-facing recipe website, ingredient search, category browsing, and PDF recipe-book export.

**Tech Stack:** Django 6.1 · Python 3.12 · SQLite · WeasyPrint · Pillow

[![Django](https://img.shields.io/badge/Django-6.1-092E20?style=flat-square&logo=django)](https://www.djangoproject.com/)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-Private-lightgrey?style=flat-square)]()

</div>

---

## 📖 Overview

SmartRecipe is a single-app Django project that serves as a personal recipe collection manager. It provides:

- **Public recipe website** — browse, search, and view recipes
- **Ingredient-based search** — find recipes by ingredients
- **Category & topic browsing** — hierarchical category tree with country flags
- **PDF recipe-book export** — compile selected recipes into a printable PDF using WeasyPrint
- **Django admin data entry** — full CRUD via the Django admin interface
- **REST API** — versioned endpoints for recipes, ingredients, categories, topics, and books

## ✨ Features

### Recipe Management
- Recipes with up to 10 steps (`step0`–`step9`), portions, cooking time, and calorie info
- Rich ingredient tracking with amounts and units (g, kg, ml, L, TL, EL, Stück, etc.)
- Optional source attribution and teaser text
- Image support for recipes, ingredients, and categories

### Organization
- **Self-referencing category tree** — nested categories with `parentRecipeCategory`
- **Country-flag categories** — mark categories with `is_country=True` for flag images
- **Recipe topics** — hierarchical topic classification
- **Recipe books** — group recipes into collections for PDF export
- **Main category marking** — flag primary categories per recipe
- The category admin list shows recipe counts, including recipes in child categories

### Search & Discovery
- **Ingredient search** — find recipes containing specific ingredients
- **Multi-ingredient search** — filter recipes by comma-separated ingredient lists with ranking
- **Category/topic browsing** — navigate by hierarchical categories

### Recipe Import
- At `/data/recipe/import/`, import a recipe from a website URL or paste its raw text (name, ingredients, and preparation). Both options use the recipe parser and save a draft for review in the admin.
- URL imports retain the source link; pasted-text imports have no source URL. The parser needs its configured local LLM service.

### PDF Export
- Compile a recipe book into a formatted PDF using WeasyPrint (with Prince as a fallback)
- Recipes appear in alphabetical order in both the HTML preview and the PDF
- Styled with custom print CSS (`data/static/data/style_print.css`)
- Triggered via `/data/export/<book_id>/recipes/`

### Public HTML styles
- `data/templates/base.html` and `data/static/data/css/site.css` define the shared responsive layout and blue palette.
- The header's blue “S” is also the favicon at `data/static/data/images/favicon.ico`; public pages link to it, and `/favicon.ico` redirects to the static asset.
- `data/static/data/css/recipe.css` styles recipe details; `data/static/data/style_print.css` styles both the book preview and its PDF.

### REST API
- `/data/api/v1/` exposes books, recipes, ingredients, ingredient types, categories, and topics via Django REST Framework.
- Standard CRUD endpoints require model-level permissions; list responses are paginated (20 items per page), with filtering available.

## 🏗️ Architecture

```
SmartRecipe/
├── smartrecipe/              # Project package
│   ├── settings.py           # Django settings (SQLite, i18n de/en)
│   ├── urls.py               # Root URL configuration
│   └── wsgi.py
├── data/                     # Single Django app
│   ├── models.py             # 9 models (Recipe, Ingredient, Category, etc.)
│   ├── views.py              # Public-facing views + PDF export
│   ├── urls.py               # URL routing
│   ├── forms.py              # Custom ModelAdmin classes
│   ├── admin.py              # Admin registration
│   ├── templates/data/       # Public HTML templates
│   ├── static/data/          # CSS, JS, assets (including the favicon)
│   ├── tests/                # API, import, PDF export, and UI tests
│   ├── media/                # User uploads (recipes, ingredients, categories)
│   ├── locale/de/            # German translations
│   ├── management/commands/  # Custom management commands
│   └── migrations/           # 27 database migrations
├── scripts/                  # Ticket management scripts (opencode/SRC)
├── Makefile                  # Build & dev commands
├── requirements.txt          # Python dependencies
└── db.sqlite3                # SQLite database
```

## 📦 Data Model

| Model | Description |
|-------|-------------|
| `Recipe` | Core recipe with name, steps (step0–step9), time, calories, portions, image |
| `Ingredient` | Ingredient with name, plural form, type, image, importance flag |
| `IngredientType` | Classification for ingredients |
| `RecipeCategory` | Self-referencing category tree with country-flag support |
| `RecipeTopic` | Self-referencing topic hierarchy |
| `RecipeBook` | Collection of recipes for PDF export |
| `RecipeIngredientRelation` | Junction table: recipe ↔ ingredient with amount & unit |
| `RecipeCategoryRelation` | Junction table: recipe ↔ category (with `is_main` flag) |
| `RecipeTopicRelation` | Junction table: recipe ↔ topic |
| `RecipePart` | Named part of a recipe (e.g., "Dough", "Filling") |

## 🚀 Getting Started

### Prerequisites

- **Python 3.12**
- **WeasyPrint** — installed with the Python requirements for PDF export

### Installation

```bash
# Create virtual environment
make venv

# Run migrations
make migrate

# Create admin superuser
make createsuperuser

# Start development server (port 8083)
make run
```

> **Note:** The server **must** run on port **8083** — the PDF export view hardcodes this address.

### Virtual Environment

The project uses a local `.venv` directory. `make` targets run tools from that environment.

## 📋 Available Commands

| Command | Description |
|---------|-------------|
| `make run` | Start dev server on port **8083** |
| `make tests` | Run the Django test suite (`manage.py test data.tests`) |
| `make makemigrations` | Create and apply migrations |
| `make migrate` | Apply pending migrations |
| `make createsuperuser` | Create admin user |
| `make pylint` | Lint the `data` package |
| `make check_media_assets` | Rename images to `<pk>.jpg` convention |
| `make clean` | Remove venv and compiled files |
| `make venv` | Create virtual environment |

## 🌐 Public Endpoints

| URL | View | Description |
|-----|------|-------------|
| `/data/` | `index` | Homepage with recipe list and topics |
| `/data/recipes/` | `recipes` | Full recipe listing |
| `/data/recipe/<id>/<name>.html` | `recipe` | Individual recipe detail page |
| `/data/categories/` | `categories` | Root categories listing |
| `/data/category/<id>/<name>.html` | `category` | Recipes in a category |
| `/data/topic/<id>` | `topic` | Recipes in a topic |
| `/data/recipe/import/` | `recipe_import` | Import a recipe from a URL or pasted text |
| `/data/recipe/import/result/<recipe_id>/` | `recipe_import_result` | View the imported recipe |
| `/data/recipes_export/<book_id>` | `recipes_export` | HTML preview of the selected recipe book |
| `/data/export/<book_id>/recipes/` | `export` | Download the selected recipe book as a PDF |
| `/data/api/v1/` | DRF router | Versioned REST API for recipe data |
| `/favicon.ico` | redirect | Serve the favicon from `/static/data/images/favicon.ico` |

## 🌍 Internationalization

- **Default language:** German (`de-de`)
- **Supported languages:** German, English
- **Translations:** `data/locale/de/LC_MESSAGES/django.po`
- Recompile after editing: `python manage.py compilemessages`

## 📝 Logging

Three separate log files track application activity:

| File | Logger | Content |
|------|--------|---------|
| `debug.log` | `data.models` | Model-level debug output |
| `django.log` | `django` | Django framework logs |
| `forms.log` | `data.forms` | Form validation logs |

## 🔧 Development Notes

- **Single-app architecture** — everything lives in the `data` app
- **Admin forms** — all custom `ModelAdmin` classes are in `data/forms.py` (not `admin.py`)
- **Image naming** — uploaded images must follow `<pk>.jpg|png` convention; use `make check_media_assets` after bulk uploads
- **Legacy code** — `__unicode__` methods, `allow_tags` attributes, and commented-out DRF code are present; leave as-is
- **Template tag** — `{% define %}` in `data/templatetags/define_action.py` tracks current ingredient part in export templates
- **Ticket system** — managed via opencode MCP server (project key: **SRC**)

## 📄 License

Private project.
