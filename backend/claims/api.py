from django.http import FileResponse, Http404
from django.urls import path
from rest_framework import serializers as s
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from config.api import Boolean, endpoint, page, payload, representation
from inventory.authorization import own_lost_reports, public_found_items
from organizations.authorization import member_organizations

from . import authorization as scope, handover, services, verification
from .models import Handover, VerificationLog, VerificationRisk


def claim_data(claim):
    return representation(claim, "public_id", "status", "created_at", "updated_at") | {
        "found_item": claim.found_item.public_id,
    }


def owner_claim_data(claim):
    return claim_data(claim) | {"lost_report": claim.lost_report.public_id if claim.lost_report_id else None}


def pickup_data(attempt):
    return representation(attempt, "public_id", "status", "scheduled_for", "completed_at") | {
        "claim": attempt.claim.public_id, "location": attempt.location.public_id,
    }


def notes():
    return s.CharField(max_length=4000, default="", allow_blank=True)


def tenant(actor, organization_id):
    return member_organizations(actor).only("pk").get(public_id=organization_id)


def staff_claim(actor, organization, claim_id):
    return scope._assigned_claims(actor, organization.pk).select_related("found_item").get(public_id=claim_id)


@endpoint("GET", "POST")
def owner_claims(request):
    if request.method in ("GET", "HEAD"):
        return page(request, scope.claimant_claims(request.user).select_related("found_item", "lost_report"), owner_claim_data)
    args = payload(request, found_item=s.UUIDField(), lost_report=s.UUIDField(required=False, allow_null=True))
    item = public_found_items().only("pk").get(public_id=args["found_item"])
    report = args.get("lost_report")
    private_report_id = own_lost_reports(request.user).only("pk").get(public_id=report).pk if report else None
    result = services.submit_claim(actor=request.user, found_item_id=item.pk, lost_report_id=private_report_id)
    return Response(owner_claim_data(result), status=201)


@endpoint("GET")
def owner_claim(request, claim_id):
    claim = scope.claimant_claims(request.user).select_related("found_item", "lost_report").get(public_id=claim_id)
    return Response(owner_claim_data(claim))


@endpoint("POST")
def owner_withdraw(request, claim_id):
    payload(request)
    claim = scope.claimant_claims(request.user).only("pk").get(public_id=claim_id)
    return Response(owner_claim_data(services.withdraw_claim(actor=request.user, claim_id=claim.pk)))


def evidence_data(row):
    return {key: row[key] for key in ("public_id", "statement", "has_attachment", "created_at")}


def evidence_list(request, rows):
    return page(request, rows, evidence_data)


@endpoint("GET", "POST", multipart=True)
def owner_evidence(request, claim_id):
    claim = scope.claimant_claims(request.user).only("pk").get(public_id=claim_id)
    if request.method in ("GET", "HEAD"):
        return evidence_list(request, scope.claimant_evidence(request.user, claim.pk))
    args = payload(request, statement=s.CharField(max_length=4000, default="", allow_blank=True),
                   source=s.FileField(required=False))
    evidence = services.add_claim_evidence(actor=request.user, claim_id=claim.pk, **args)
    return Response(
        representation(evidence, "public_id", "statement", "created_at") | {"has_attachment": bool(evidence.attachment)},
        status=201,
    )


def attachment_response(stream):
    response = FileResponse(stream, content_type="application/octet-stream", as_attachment=True, filename="evidence")
    response["X-Content-Type-Options"] = "nosniff"
    return response


@endpoint("GET")
def owner_attachment(request, claim_id, evidence_id):
    claim = scope.claimant_claims(request.user).only("pk").get(public_id=claim_id)
    return attachment_response(services.open_claimant_attachment(
        actor=request.user, claim_id=claim.pk, evidence_id=evidence_id,
    ))


@endpoint("GET")
def owner_requests(request, claim_id):
    claim = scope.claimant_claims(request.user).only("pk").get(public_id=claim_id)
    rows = verification.claimant_evidence_requests(request.user, claim.pk)
    return page(request, rows, lambda row: {"created_at": row["created_at"]})


@endpoint("GET")
def owner_pickups(request):
    attempts = Handover.objects.filter(claim__in=scope.claimant_claims(request.user)).select_related("claim", "location")
    return page(request, attempts, pickup_data)


@endpoint("GET")
def staff_claims(request, organization_id, claim_id=None):
    org = tenant(request.user, organization_id)
    if claim_id is not None:
        return Response(claim_data(staff_claim(request.user, org, claim_id)))
    return page(request, scope._assigned_claims(request.user, org.pk).select_related("found_item"), claim_data)


@endpoint("GET")
def staff_evidence(request, organization_id, claim_id):
    org = tenant(request.user, organization_id)
    claim = staff_claim(request.user, org, claim_id)
    return evidence_list(request, scope.assigned_evidence(request.user, org.pk, claim.pk))


@endpoint("GET")
def staff_attachment(request, organization_id, claim_id, evidence_id):
    org = tenant(request.user, organization_id)
    claim = staff_claim(request.user, org, claim_id)
    return attachment_response(services.open_assigned_attachment(
        actor=request.user, organization_id=org.pk, claim_id=claim.pk, evidence_id=evidence_id,
    ))


@endpoint("GET")
def staff_verification(request, organization_id, claim_id):
    org = tenant(request.user, organization_id)
    claim = staff_claim(request.user, org, claim_id)
    rows = verification.assigned_verification_log(request.user, org.pk, claim.pk)
    return page(request, rows, lambda row: {
        key: row[key] for key in ("decision", "risk_level", "notes", "created_at")
    })


@endpoint("POST")
def staff_review_command(request, organization_id, claim_id, operation):
    commands = {
        "start": (verification.start_claim_review, {"risk_level": s.ChoiceField(choices=VerificationRisk)}),
        "escalate": (verification.escalate_claim_risk, {}),
        "request-evidence": (verification.request_claim_evidence, {"notes": notes()}),
        "verify-independently": (verification.independently_verify_claim, {"notes": notes()}),
        "approve": (verification.approve_claim, {"notes": notes()}),
        "reject": (verification.reject_claim, {"notes": notes()}),
        "revoke": (verification.revoke_claim_approval, {"notes": notes()}),
    }
    if operation not in commands:
        raise Http404
    org = tenant(request.user, organization_id)
    claim = staff_claim(request.user, org, claim_id)
    command, fields = commands[operation]
    result = command(actor=request.user, organization_id=org.pk, claim_id=claim.pk, **payload(request, **fields))
    if isinstance(result, VerificationLog):
        return Response(representation(result, "decision", "risk_level", "created_at"))
    return Response(claim_data(result))


@endpoint("POST")
def staff_schedule(request, organization_id, claim_id):
    org = tenant(request.user, organization_id)
    claim = staff_claim(request.user, org, claim_id)
    args = payload(request, scheduled_for=s.DateTimeField(required=False, allow_null=True))
    return Response(pickup_data(handover.schedule_handover(
        actor=request.user, organization_id=org.pk, claim_id=claim.pk, **args,
    )), status=201)


def scoped_pickups(actor, org):
    return Handover.objects.filter(
        organization=org, claim__in=scope._assigned_claims(actor, org.pk),
    ).select_related("claim", "location")


@endpoint("GET")
def staff_pickups(request, organization_id):
    org = tenant(request.user, organization_id)
    return page(request, scoped_pickups(request.user, org), pickup_data)


@endpoint("POST")
def staff_pickup_command(request, organization_id, handover_id, operation):
    org = tenant(request.user, organization_id)
    attempt = scoped_pickups(request.user, org).get(public_id=handover_id)
    common = {"actor": request.user, "organization_id": org.pk, "handover_id": attempt.pk}
    if operation == "cancel":
        args = payload(request, clear_approval=Boolean(default=False), notes=notes())
        result = handover.cancel_handover(**common, **args)
    elif operation == "complete":
        args = payload(
            request, recipient_confirmed=Boolean(), acknowledged=Boolean(),
            observed_risk=s.ChoiceField(choices=VerificationRisk), resolve_linked_report=Boolean(default=False),
        )
        if not args.pop("recipient_confirmed"):
            raise ValidationError({"recipient_confirmed": "Confirm the approved claimant in person."})
        result = handover.complete_handover(**common, confirmed_recipient_id=attempt.claim.claimant_id, **args)
    else:
        raise Http404
    return Response(pickup_data(result))


staff_urls = [
    path("claims/", staff_claims),
    path("claims/<uuid:claim_id>/", staff_claims),
    path("claims/<uuid:claim_id>/evidence/", staff_evidence),
    path("claims/<uuid:claim_id>/evidence/<uuid:evidence_id>/attachment/", staff_attachment),
    path("claims/<uuid:claim_id>/verification/", staff_verification),
    path("claims/<uuid:claim_id>/verification/<str:operation>/", staff_review_command),
    path("claims/<uuid:claim_id>/schedule-pickup/", staff_schedule),
    path("pickups/", staff_pickups),
    path("pickups/<uuid:handover_id>/<str:operation>/", staff_pickup_command),
]

urlpatterns = [
    path("owner/claims/", owner_claims),
    path("owner/claims/<uuid:claim_id>/", owner_claim),
    path("owner/claims/<uuid:claim_id>/withdraw/", owner_withdraw),
    path("owner/claims/<uuid:claim_id>/evidence/", owner_evidence),
    path("owner/claims/<uuid:claim_id>/evidence/<uuid:evidence_id>/attachment/", owner_attachment),
    path("owner/claims/<uuid:claim_id>/requests/", owner_requests),
    path("owner/pickups/", owner_pickups),
]
