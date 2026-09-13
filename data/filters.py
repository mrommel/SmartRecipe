import django_filters
from django.db.models import Q
from .models import Recipe, Ingredient, RecipeCategory, RecipeTopic, RecipeBook, IngredientType


class RecipeFilter(django_filters.FilterSet):
    category = django_filters.ModelMultipleChoiceFilter(
        field_name='categories', to_field_name='recipeCategory__id',
        queryset=RecipeCategory.objects.all()
    )
    topic = django_filters.ModelMultipleChoiceFilter(
        field_name='topics', to_field_name='recipeTopic__id',
        queryset=RecipeTopic.objects.all()
    )
    ingredient = django_filters.ModelMultipleChoiceFilter(
        field_name='ingredients', to_field_name='ingredient__id',
        queryset=Ingredient.objects.all()
    )
    book = django_filters.NumberFilter(field_name='books__recipeBook__id')
    main_category = django_filters.BooleanFilter(field_name='recipecategoryrelation__is_main')
    time_lte = django_filters.NumberFilter(field_name='time', lookup_expr='lte')
    time_gte = django_filters.NumberFilter(field_name='time', lookup_expr='gte')
    calories_lte = django_filters.NumberFilter(field_name='calories', lookup_expr='lte')
    search = django_filters.CharFilter(method='search_recipes')

    class Meta:
        model = Recipe
        fields = ['time_lte', 'time_gte', 'calories_lte', 'portions']

    def search_recipes(self, queryset, name, value):
        return queryset.filter(
            Q(name__icontains=value) |
            Q(teaser__icontains=value) |
            Q(description__icontains=value)
        )


class IngredientFilter(django_filters.FilterSet):
    type = django_filters.NumberFilter(field_name='type_id')
    important = django_filters.BooleanFilter(field_name='important')

    class Meta:
        model = Ingredient
        fields = ['type', 'important']


class RecipeCategoryFilter(django_filters.FilterSet):
    parent = django_filters.NumberFilter(field_name='parentRecipeCategory_id')
    is_country = django_filters.BooleanFilter(field_name='is_country')

    class Meta:
        model = RecipeCategory
        fields = ['parent', 'is_country']


class RecipeTopicFilter(django_filters.FilterSet):
    parent = django_filters.NumberFilter(field_name='parentRecipeTopic_id')

    class Meta:
        model = RecipeTopic
        fields = ['parent']


class RecipeBookFilter(django_filters.FilterSet):
    search = django_filters.CharFilter(method='search_books')

    class Meta:
        model = RecipeBook
        fields = []

    def search_books(self, queryset, name, value):
        return queryset.filter(name__icontains=value)
