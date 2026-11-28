from rest_framework import serializers

from .models import User


class MeSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "clerk_user_id",
            "email",
            "full_name",
            "phone",
            "role",
            "is_active",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "clerk_user_id",
            "email",
            "role",
            "is_active",
            "created_at",
        ]


class AdminUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "clerk_user_id",
            "email",
            "full_name",
            "phone",
            "role",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class RoleUpdateSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=User.Role.choices)


class ActiveUpdateSerializer(serializers.Serializer):
    is_active = serializers.BooleanField()
