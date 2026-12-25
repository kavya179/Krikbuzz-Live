"""
Serializers for signup, login, and authenticated user profiles.
"""

from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed

from accounts.models import User


class UserSerializer(serializers.ModelSerializer):
    """Serializer for exposing safe user details and updating profile name only."""

    class Meta:
        model = User
        fields = ('id', 'name', 'email', 'role', 'date_joined')
        read_only_fields = ('id', 'email', 'role', 'date_joined')

    def validate_name(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError('Name cannot be blank.')
        return cleaned


class SignupSerializer(serializers.Serializer):
    """Serializer for public user registration (always assigns the 'fan' role)."""

    name = serializers.CharField(max_length=150, required=True)
    email = serializers.EmailField(max_length=255, required=True)
    password = serializers.CharField(
        write_only=True,
        required=True,
        trim_whitespace=False,
    )

    def validate_name(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError('Name cannot be blank.')
        return cleaned

    def validate_email(self, value):
        normalized = value.strip().lower()
        if User.objects.filter(email__iexact=normalized).exists():
            raise serializers.ValidationError('A user with this email already exists.')
        return normalized

    def validate_password(self, value):
        validate_password(value)
        return value

    def create(self, validated_data):
        # Always enforce 'fan' role regardless of any extra fields sent in payload.
        return User.objects.create_user(
            email=validated_data['email'],
            name=validated_data['name'],
            password=validated_data['password'],
            role=User.Role.FAN,
        )


class LoginSerializer(serializers.Serializer):
    """Serializer for authenticating users via email and password."""

    email = serializers.EmailField(required=True)
    password = serializers.CharField(
        write_only=True,
        required=True,
        trim_whitespace=False,
    )

    def validate(self, attrs):
        email = attrs['email'].strip().lower()
        password = attrs['password']

        user = authenticate(
            request=self.context.get('request'),
            email=email,
            password=password,
        )
        if not user:
            raise AuthenticationFailed('Invalid email or password.')

        attrs['user'] = user
        return attrs
