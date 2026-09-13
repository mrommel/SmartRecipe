from django.db.migrations.serializer import BaseSerializer, SequenceSerializer, TypeSerializer
from rest_framework import serializers

from .models import (
    Recipe, IngredientType, Ingredient, RecipeCategory,
    RecipeBook, RecipeIngredientRelation, RecipeCategoryRelation,
    RecipeTopic, RecipeTopicRelation, RecipeBookRecipeRelation,
    RecipeStep
)


class ReceiptIngredientRelationSerializer(BaseSerializer):

    def __init__(self, value):
        self.value = value

    def serialize(self):
        ingredients = []

        for ingredient_relation in self.value:
            ingredient = dict()
            ingredient['id'] = ingredient_relation.ingredient.id
            ingredient['quantity'] = ingredient_relation.amount
            ingredient['type'] = ingredient_relation.amount_type
            ingredients.append(ingredient)

        return ingredients


class ReceiptCategoriesRelationSerializer(BaseSerializer):

    def __init__(self, value):
        self.value = value

    def serialize(self):
        categories = []

        for category_relation in self.value:
            if not category_relation.recipeCategory.is_country:
                category = dict()
                category['id'] = category_relation.recipeCategory.id
                categories.append(category)

        return categories


class CountryCategorySerializer(BaseSerializer):

    def __init__(self, value):
        self.value = value

    def serialize(self):
        name = ''
        flag = ''
        has_country = False

        for item in self.value:
            name = item.name
            flag = '/media/%s' % item.image.name
            has_country = True

        if has_country:
            return {
                'country': {
                    'name': name,
                    'flag': flag
                }
            }
        else:
            return {
                'country': {
                }
            }


class ReceiptStepSerializer(BaseSerializer):

    def __init__(self, value):
        self.value = value

    def serialize(self):
        return {
            'step': {
                'index': self.value.index,
                'text': self.value.text
            }
        }

#
# class ReceiptStepSerializer(SequenceSerializer):
#
#     def __init__(self, value):
#         self.value = value
#
#     #child = ReceiptStepSerializer()
#
#
# class ReceiptSerializer(HyperlinkedModelSerializer):
#
#     class Meta:
#         model = Receipt
#         fields = (
#             'id', 'name', 'teaser', 'description', 'image_url', 'time', 'calories', 'portions', 'steps', 'countries',
#             'ingredients', 'categories',)
#
#
# class IngredientTypeSerializer(HyperlinkedModelSerializer):
#
#     class Meta:
#         model = IngredientType
#         fields = ('name',)
#
#
# class IngredientSerializer(HyperlinkedModelSerializer):
#
#     class Meta:
#         model = Ingredient
#         fields = ('id', 'name', 'type', 'image_url',)
#
#
# class CategorySerializer(HyperlinkedModelSerializer):
#
#     def __init__(self, value):
#         self.value = value
#
#     class Meta:
#         model = ReceiptCategory
#         fields = ('id', 'path', 'name', 'parent_id', 'number_of_receipts', 'image_url',)


# =============================================================================
# DRF Serializers for API (SRC-136)
# =============================================================================


class RecipeStepSerializer(serializers.Serializer):
    index = serializers.IntegerField()
    text = serializers.CharField()


class RecipeIngredientRelationSerializer(serializers.ModelSerializer):
    ingredient_name = serializers.CharField(source='ingredient.name', read_only=True)
    ingredient_plural = serializers.CharField(source='ingredient.plural', read_only=True)
    quantity_str = serializers.CharField(source='quantity', read_only=True)
    ingredient_image = serializers.CharField(source='ingredient.image_url', read_only=True, allow_null=True)

    class Meta:
        model = RecipeIngredientRelation
        fields = [
            'id', 'recipe', 'ingredient', 'recipe_part', 'order',
            'amount', 'amount_type', 'ingredient_name', 'ingredient_plural',
            'quantity_str', 'ingredient_image'
        ]
        read_only_fields = ['id']


class RecipeCategoryRelationSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='recipeCategory.name', read_only=True)
    category_path = serializers.CharField(source='recipeCategory.path', read_only=True)
    category_is_country = serializers.BooleanField(source='recipeCategory.is_country', read_only=True)

    class Meta:
        model = RecipeCategoryRelation
        fields = ['id', 'recipe', 'recipeCategory', 'is_main', 'category_name', 'category_path', 'category_is_country']
        read_only_fields = ['id']


class RecipeTopicRelationSerializer(serializers.ModelSerializer):
    topic_name = serializers.CharField(source='recipeTopic.name', read_only=True)
    topic_path = serializers.CharField(source='recipeTopic.path', read_only=True)

    class Meta:
        model = RecipeTopicRelation
        fields = ['id', 'recipe', 'recipeTopic', 'topic_name', 'topic_path']
        read_only_fields = ['id']


class RecipeBookSerializer(serializers.ModelSerializer):
    number_of_recipes = serializers.SerializerMethodField()

    class Meta:
        model = RecipeBook
        fields = ['id', 'name', 'number_of_recipes']

    def get_number_of_recipes(self, obj):
        return len(obj.recipes())


class RecipeSerializer(serializers.ModelSerializer):
    ingredients = RecipeIngredientRelationSerializer(many=True, read_only=True)
    categories = RecipeCategoryRelationSerializer(many=True, read_only=True)
    topics = RecipeTopicRelationSerializer(many=True, read_only=True)
    books = serializers.SerializerMethodField()
    steps = RecipeStepSerializer(many=True, read_only=True)
    image_url = serializers.CharField(read_only=True, allow_null=True)
    time_str = serializers.CharField(read_only=True, allow_null=True)

    class Meta:
        model = Recipe
        fields = [
            'id', 'name', 'teaser', 'description', 'image', 'image_url',
            'time', 'calories', 'portions', 'steps', 'ingredients',
            'categories', 'topics', 'books', 'source',
            'created_at', 'updated_at', 'time_str'
        ]
        read_only_fields = ['created_at', 'updated_at']

    def get_books(self, obj):
        book_relations = RecipeBookRecipeRelation.objects.filter(recipe=obj)
        return [
            {
                'id': rel.recipeBook.id,
                'name': rel.recipeBook.name
            }
            for rel in book_relations
        ]


class IngredientSerializer(serializers.ModelSerializer):
    image_url = serializers.CharField(read_only=True, allow_null=True)
    type_name = serializers.CharField(source='type.name', read_only=True, allow_null=True)
    number_of_recipes = serializers.SerializerMethodField()

    class Meta:
        model = Ingredient
        fields = [
            'id', 'name', 'plural', 'type', 'type_name',
            'image', 'image_url', 'important', 'number_of_recipes'
        ]
        read_only_fields = ['id']

    def get_number_of_recipes(self, obj):
        return obj.number_of_recipes()


class IngredientTypeSerializer(serializers.ModelSerializer):
    number_of_ingredients = serializers.SerializerMethodField()

    class Meta:
        model = IngredientType
        fields = ['id', 'name', 'number_of_ingredients']

    def get_number_of_ingredients(self, obj):
        return obj.ingredient_type.count()


class RecipeCategorySerializer(serializers.ModelSerializer):
    image_url = serializers.CharField(read_only=True, allow_null=True)
    parent_id = serializers.IntegerField(source='parentRecipeCategory_id', read_only=True, allow_null=True)
    number_of_recipes = serializers.SerializerMethodField()
    path = serializers.CharField(read_only=True)
    children = serializers.SerializerMethodField()

    class Meta:
        model = RecipeCategory
        fields = [
            'id', 'name', 'parent_id', 'path', 'image', 'image_url',
            'is_country', 'children', 'number_of_recipes'
        ]
        read_only_fields = ['id']

    def get_number_of_recipes(self, obj):
        return obj.number_of_recipes()

    def get_children(self, obj):
        children = obj.children()
        return RecipeCategorySerializer(children, many=True).data


class RecipeTopicSerializer(serializers.ModelSerializer):
    parent_id = serializers.IntegerField(source='parentRecipeTopic_id', read_only=True, allow_null=True)
    path = serializers.CharField(read_only=True)
    children = serializers.SerializerMethodField()

    class Meta:
        model = RecipeTopic
        fields = ['id', 'name', 'parent_id', 'path', 'children']
        read_only_fields = ['id']

    def get_children(self, obj):
        children = obj.children()
        return RecipeTopicSerializer(children, many=True).data
