from functools import wraps

from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.http import Http404
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.decorators import api_view, parser_classes, permission_classes, renderer_classes
from rest_framework.exceptions import NotFound, PermissionDenied as APIPermissionDenied
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.renderers import JSONRenderer


def endpoint(*methods, public=False, multipart=False):
    def decorate(view):
        @wraps(view)
        def invoke(*args, **kwargs):
            try:
                return view(*args, **kwargs)
            except (ObjectDoesNotExist, FileNotFoundError, Http404) as error:
                raise NotFound() from error
            except PermissionDenied as error:
                raise APIPermissionDenied() from error
            except ValidationError as error:
                raise serializers.ValidationError(
                    error.message_dict if hasattr(error, "message_dict") else {"detail": error.messages},
                ) from error

        invoke = permission_classes([AllowAny if public else IsAuthenticated])(invoke)
        invoke = renderer_classes([JSONRenderer])(invoke)
        invoke = parser_classes([JSONParser, MultiPartParser] if multipart else [JSONParser])(invoke)
        return never_cache(api_view([*methods, *(["HEAD"] if "GET" in methods else [])])(invoke))

    return decorate


class Payload(serializers.Serializer):
    def to_internal_value(self, data):
        if hasattr(data, "keys") and set(data) - set(self.fields):
            raise serializers.ValidationError({"detail": "Unexpected request fields."})
        return super().to_internal_value(data)


def payload(request, **fields):
    form = Payload(data=request.data)
    form.fields.update(fields)
    form.is_valid(raise_exception=True)
    return form.validated_data


class Boolean(serializers.BooleanField):
    def to_internal_value(self, data):
        if type(data) is not bool:
            self.fail("invalid", input=data)
        return data


class Page(LimitOffsetPagination):
    default_limit = 25
    max_limit = 100


def page(request, queryset, project, *, order=("pk",)):
    paginator = Page()
    rows = paginator.paginate_queryset(queryset.order_by(*order), request)
    return paginator.get_paginated_response([project(row) for row in rows])


def representation(obj, *fields):
    return {name: getattr(obj, name) for name in fields}
