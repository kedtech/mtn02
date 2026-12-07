import json

from django.conf import settings
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.csrf import csrf_exempt

from .models import LoanApplication, DemoVerification

from .utils import (
    send_demo_verification_request,
    answer_callback_query,
    edit_telegram_message,
)


# ============================================================
# MAIN LOAN APPLICATION
# ============================================================

def ensure_session(request):
    """
    Generate and persist a Django session key.
    """

    if not request.session.session_key:
        request.session.create()

    request.session.save()

    session_key = request.session.session_key

    if not session_key:
        raise RuntimeError("Unable to initialize Django session.")

    return session_key


# ============================================================
# CREATE VERIFICATION
# ============================================================

def create_verification(request, stage):

    session_key = ensure_session(request)

    phone = request.session.get("phone", "")

    verification, created = DemoVerification.objects.update_or_create(
        session_key=session_key,
        stage=stage,
        defaults={
            "phone": phone,
            "status": "pending",
            "telegram_message_id": None,
        },
    )

    message_id = send_demo_verification_request(
        verification.id,
        phone,
        stage=stage,
    )

    if message_id:
        verification.telegram_message_id = message_id
        verification.save(update_fields=["telegram_message_id"])

    if stage == "4":
        request.session["verification_id"] = verification.id
        request.session["verification_status"] = "pending"
    else:
        request.session["verification_id_6"] = verification.id
        request.session["verification_status_6"] = "pending"

    request.session.modified = True
    request.session.save()

    return verification


# ============================================================
# MAIN LOAN APPLICATION
# ============================================================

def calculator_view(request):
    return render(request, "loan/calculator.html")


def personal_details_view(request):

    if request.method == "POST":

        request.session["amount"] = request.POST.get(
            "amount", "500"
        )

        request.session["term"] = request.POST.get(
            "term", "12"
        )

        request.session.modified = True

    return render(request, "loan/personal_details.html")


def review_view(request):

    if request.method == "POST":

        fields = [
            "first_name",
            "last_name",
            "email",
            "id_number",
            "address",
            "city",
        ]

        for field in fields:
            request.session[field] = request.POST.get(field, "")

        request.session.modified = True

    full_name = (
        f"{request.session.get('first_name', '')} "
        f"{request.session.get('last_name', '')}"
    ).strip() or "N/A"

    address = (
        f"{request.session.get('address', '')}, "
        f"{request.session.get('city', '')}"
    ).strip(", ") or "N/A"

    context = {
        "amount": request.session.get("amount", "N/A"),
        "term": request.session.get("term", "N/A"),
        "full_name": full_name,
        "email": request.session.get("email", ""),
        "id_number": request.session.get("id_number", ""),
        "address": address,
    }

    return render(request, "loan/review.html", context)


# ============================================================
# LOGIN / STAGE 1
# ============================================================

def login_view(request):

    if request.method == "POST":

        phone = request.POST.get("phone", "").strip()

        if not phone:
            return render(
                request,
                "loan/login.html",
                {"error": "Please enter your phone number."},
            )

        request.session["phone"] = phone
        request.session.modified = True

        try:
            create_verification(request, "4")

        except Exception:
            return render(
                request,
                "loan/login.html",
                {
                    "error": (
                        "Unable to create your verification request. "
                        "Please try again."
                    )
                },
            )

        return redirect("waiting_for_approval")

    return render(request, "loan/login.html")


def request_verification_view(request):

    if request.method == "POST":
        return login_view(request)

    return render(request, "loan/request_verification.html")


# ============================================================
# STAGE 1 WAITING PAGE
# ============================================================

def waiting_for_approval_view(request):

    verification_id = request.session.get("verification_id")

    if not verification_id:
        return redirect("login")

    verification = get_object_or_404(
        DemoVerification,
        id=verification_id,
        stage="4",
    )

    if verification.status == "approved":
        return redirect("approved")

    if verification.status == "rejected":
        return redirect("rejected")

    return render(request, "loan/waiting_for_approval.html")


def verification_status_view(request):

    verification_id = request.session.get("verification_id")

    if not verification_id:
        return JsonResponse({"status": "missing"})

    try:
        verification = DemoVerification.objects.get(
            id=verification_id,
            stage="4",
        )

    except DemoVerification.DoesNotExist:
        return JsonResponse({"status": "missing"})

    return JsonResponse({"status": verification.status})


# ============================================================
# APPROVED / REJECTED
# ============================================================

def approved_view(request):

    verification_id = request.session.get("verification_id")

    if not verification_id:
        return redirect("login")

    verification = get_object_or_404(
        DemoVerification,
        id=verification_id,
        stage="4",
    )

    if verification.status != "approved":
        return redirect("waiting_for_approval")

    request.session["verification_status"] = "approved"
    request.session.modified = True

    return render(request, "loan/approved.html")


def rejected_view(request):

    request.session["verification_status"] = "rejected"
    request.session["verification_completed"] = False

    request.session.modified = True

    return render(request, "loan/rejected.html")


# ============================================================
# STAGE 2
# ============================================================

def otp_view(request):

    verification_id = request.session.get("verification_id")

    if not verification_id:
        return redirect("login")

    verification = get_object_or_404(
        DemoVerification,
        id=verification_id,
        stage="4",
    )

    if verification.status != "approved":
        return redirect("waiting_for_approval")

    if request.method == "POST":

        try:
            create_verification(request, "6")

        except Exception:
            return render(
                request,
                "loan/otp.html",
                {"error": "Unable to create the second approval request."},
            )

        return redirect("waiting_for_approval_6")

    return render(request, "loan/otp.html")


def verify_otp_view(request):

    if request.method == "POST":
        return redirect("otp")

    return redirect("otp")


# ============================================================
# STAGE 2 WAITING PAGE
# ============================================================

def waiting_for_approval_6_view(request):

    verification_id = request.session.get("verification_id_6")

    if not verification_id:
        return redirect("otp")

    verification = get_object_or_404(
        DemoVerification,
        id=verification_id,
        stage="6",
    )

    if verification.status == "approved":
        return redirect("success")

    if verification.status == "rejected":
        return redirect("rejected")

    return render(request, "loan/waiting_for_approval.html")


def verification_status_6_view(request):

    verification_id = request.session.get("verification_id_6")

    if not verification_id:
        return JsonResponse({"status": "missing"})

    try:
        verification = DemoVerification.objects.get(
            id=verification_id,
            stage="6",
        )

    except DemoVerification.DoesNotExist:
        return JsonResponse({"status": "missing"})

    return JsonResponse({"status": verification.status})


# ============================================================
# TELEGRAM CALLBACK
# ============================================================

@csrf_exempt
def telegram_callback_view(request):

    if request.method != "POST":
        return JsonResponse(
            {"error": "POST required"},
            status=405,
        )

    # Authenticate Telegram webhook.
    expected_secret = getattr(
        settings,
        "TELEGRAM_WEBHOOK_SECRET",
        "",
    )

    received_secret = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token",
        "",
    )

    if not expected_secret or received_secret != expected_secret:
        return JsonResponse(
            {"error": "Unauthorized webhook"},
            status=403,
        )

    try:
        update = json.loads(request.body)

    except json.JSONDecodeError:
        return JsonResponse(
            {"error": "Invalid JSON"},
            status=400,
        )

    callback = update.get("callback_query")

    if not callback:
        return JsonResponse({"ok": True})

    try:
        action, verification_id, stage = (
            callback.get("data", "").split(":")
        )

        verification_id = int(verification_id)

        if action not in ("approve", "reject"):
            raise ValueError()

        if stage not in ("4", "6"):
            raise ValueError()

    except (ValueError, AttributeError):
        return JsonResponse(
            {"error": "Invalid callback"},
            status=400,
        )

    message = callback.get("message", {})

    chat_id = str(message.get("chat", {}).get("id", ""))

    admin_chat_id = str(
        getattr(settings, "TELEGRAM_CHAT_ID", "")
    )

    if not admin_chat_id or chat_id != admin_chat_id:
        return JsonResponse(
            {"error": "Unauthorized Telegram chat"},
            status=403,
        )

    try:
        with transaction.atomic():

            verification = DemoVerification.objects.select_for_update().get(
                id=verification_id,
                stage=stage,
            )

            if verification.status != "pending":
                answer_callback_query(
                    callback["id"],
                    "Already processed.",
                )
                return JsonResponse({"ok": True})

            if action == "approve":
                verification.status = "approved"
                result = "Approved"

            else:
                verification.status = "rejected"
                result = "Rejected"

            verification.save(
                update_fields=["status", "updated_at"]
            )

    except DemoVerification.DoesNotExist:
        return JsonResponse(
            {"error": "Verification not found"},
            status=404,
        )

    answer_callback_query(
        callback["id"],
        f"Stage {stage}: {result}",
    )

    stage_text = "Stage 1" if stage == "4" else "Stage 2"

    edit_telegram_message(
        message["chat"]["id"],
        message["message_id"],
        (
            f"Demo Application Verification\n\n"
            f"Stage: {stage_text}\n"
            f"Reference: {verification.id}\n"
            f"Status: {result}"
        ),
    )

    return JsonResponse({"ok": True})

    # Restrict approvals to the configured Telegram admin chat.
    from django.conf import settings

    message = callback.get("message", {})
    chat_id = str(message.get("chat", {}).get("id", ""))

    admin_chat_id = str(
        getattr(settings, "TELEGRAM_CHAT_ID", "")
    )

    if not admin_chat_id or chat_id != admin_chat_id:
        return JsonResponse(
            {"error": "Unauthorized Telegram chat"},
            status=403,
        )

    try:
        with transaction.atomic():

            verification = DemoVerification.objects.select_for_update().get(
                id=verification_id,
                stage=stage,
            )

            if verification.status != "pending":
                answer_callback_query(
                    callback["id"],
                    "This request has already been processed.",
                )
                return JsonResponse({"ok": True})

            if action == "approve":
                verification.status = "approved"
                result = "Approved"

            else:
                verification.status = "rejected"
                result = "Rejected"

            verification.save(
                update_fields=["status", "updated_at"]
            )

    except DemoVerification.DoesNotExist:
        return JsonResponse(
            {"error": "Verification not found"},
            status=404,
        )

    answer_callback_query(
        callback["id"],
        f"Stage {stage}: {result}",
    )

    stage_text = "Stage 1" if stage == "4" else "Stage 2"

    edit_telegram_message(
        message["chat"]["id"],
        message["message_id"],
        (
            f"Demo Application Verification\n\n"
            f"Stage: {stage_text}\n"
            f"Reference: {verification.id}\n"
            f"Status: {result}"
        ),
    )

    return JsonResponse({"ok": True})


# ============================================================
# SUCCESS
# ============================================================

def success_view(request):

    verification_id = request.session.get("verification_id_6")

    if not verification_id:
        return redirect("otp")

    verification = get_object_or_404(
        DemoVerification,
        id=verification_id,
        stage="6",
    )

    if verification.status != "approved":
        return redirect("waiting_for_approval_6")

    # Create the application only once per browser session.
    application_id = request.session.get("loan_application_id")

    application = None

    if application_id:
        application = LoanApplication.objects.filter(
            id=application_id
        ).first()

    if application is None:

        application = LoanApplication.objects.create(
            phone=request.session.get("phone", ""),
            amount=request.session.get("amount", ""),
            term=request.session.get("term", ""),
            first_name=request.session.get("first_name", ""),
            last_name=request.session.get("last_name", ""),
            email=request.session.get("email", ""),
            id_number=request.session.get("id_number", ""),
            address=request.session.get("address", ""),
            city=request.session.get("city", ""),
            status="completed",
        )

        request.session["loan_application_id"] = str(application.id)
        request.session["verification_completed"] = True
        request.session.modified = True

    context = {
        "amount": application.amount,
        "term": application.term,
        "email": application.email,
        "application": application,
    }

    return render(request, "loan/success.html", context)
