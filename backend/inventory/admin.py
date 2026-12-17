from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path
from django.utils.decorators import method_decorator
from django.views.decorators.http import require_safe

from config.operations_admin import OperationsAdmin, selected_organization

from organizations.authorization import is_organization_admin

from . import publication
from .publication_api import review_previews
from .authorization import assigned_found_items, assigned_found_reports
from .models import FoundItem, FoundReport, PublicationReview


@admin.register(FoundReport)
class FoundReportAdmin(OperationsAdmin):
    fields = readonly_fields = list_display = ("public_id", "status", "created_at")

    def get_queryset(self, request):
        return assigned_found_reports(request.user, selected_organization(request))


@admin.register(FoundItem)
class FoundItemAdmin(OperationsAdmin):
    fields = readonly_fields = list_display = ("public_id", "status", "received_at")

    def get_queryset(self, request):
        return assigned_found_items(request.user, selected_organization(request))

    change_list_template = "admin/inventory/founditem/change_list.html"

    def get_urls(self):
        return [
            path("publication/", self.admin_site.admin_view(self.publication_queue), name="inventory_publication_queue"),
            path(
                "publication/<uuid:item_id>/", self.admin_site.admin_view(self.publication_review),
                name="inventory_publication_review",
            ),
        ] + super().get_urls()

    @method_decorator(require_safe)
    def publication_queue(self, request):
        org_id = selected_organization(request)
        if org_id is None:
            raise PermissionDenied
        items = publication.publication_scope(request.user, org_id).filter(
            Q(publication_review__state=PublicationReview.State.PENDING) | Q(status=FoundItem.Status.LISTED),
        ).select_related("publication_review").order_by("pk")
        page = Paginator(items, 25).get_page(request.GET.get("page"))
        return TemplateResponse(request, "admin/inventory/founditem/publication_queue.html", {
            **self.admin_site.each_context(request), "title": "Publication reviews", "page": page,
        })

    def publication_review(self, request, item_id):
        if request.method not in ("GET", "HEAD", "POST"):
            return HttpResponseNotAllowed(["GET", "HEAD", "POST"])
        org_id = selected_organization(request)
        if org_id is None:
            raise PermissionDenied
        item = get_object_or_404(publication.publication_scope(request.user, org_id), public_id=item_id)
        review = get_object_or_404(PublicationReview.objects.select_related("item__organization"), item=item)
        is_admin = is_organization_admin(request.user, org_id)
        form = PublicationDecisionForm(request.POST if request.method == "POST" else None,
                                       initial={"revision": review.revision})
        if request.method == "POST" and form.is_valid():
            common = {"actor": request.user, "organization_id": org_id, "item_id": item_id}
            action = form.cleaned_data["action"]
            try:
                if action == "unpublish":
                    publication.unpublish(**common, revision=form.cleaned_data["revision"], reason=form.cleaned_data["reason"])
                elif action == "approve":
                    publication.publish(**common, revision=form.cleaned_data["revision"], sensitive=True,
                                        reviewed=form.cleaned_data["reviewed"])
                else:
                    publication.reject_publication(**common, revision=form.cleaned_data["revision"],
                                                   reason=form.cleaned_data["reason"])
            except ValidationError as error:
                form.add_error(None, error)
            except ObjectDoesNotExist as error:
                raise Http404 from error
            else:
                self.message_user(request, "Publication decision recorded.", messages.SUCCESS)
                return redirect("admin:inventory_publication_queue")
        return TemplateResponse(request, "admin/inventory/founditem/publication_review.html", {
            **self.admin_site.each_context(request), "title": "Publication review", "review": review,
            "previews": review_previews(review), "form": form,
            "can_decide": is_admin and review.state == PublicationReview.State.PENDING,
            "can_unpublish": item.status == FoundItem.Status.LISTED,
        }, status=400 if request.method == "POST" else 200)


class PublicationDecisionForm(forms.Form):
    revision = forms.UUIDField(widget=forms.HiddenInput)
    action = forms.ChoiceField(choices=[("approve", "Approve"), ("reject", "Reject"), ("unpublish", "Unpublish")])
    reason = forms.ChoiceField(choices=[("", "Choose a reason"), *[
        (reason.value, reason.label) for reason in publication.MANUAL_REASONS
    ]], required=False)
    reviewed = forms.BooleanField(required=False, label="I reviewed the public description and preview photographs")
