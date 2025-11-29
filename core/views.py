from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ObjectDoesNotExist
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import render, get_object_or_404, redirect
from django.views.generic import ListView, DetailView, View
from django.utils import timezone
from django.urls import reverse
from .forms import CheckoutForm, CouponForm, RefundForm
from .models import (
    Item,
    OrderItem,
    Order,
    BillingAddress,
    Payment,
    Coupon,
    Refund,
    Category,
)
from django.http import HttpResponseRedirect

import random
import string
import stripe

stripe.api_key = settings.STRIPE_SECRET_KEY


def create_ref_code():
    return ''.join(random.choices(string.ascii_lowercase + string.digits, k=20))


class PaymentView(View):
    def get(self, *args, **kwargs):
        try:
            order = Order.objects.get(user=self.request.user, ordered=False)
        except Order.DoesNotExist:
            messages.warning(self.request, "You do not have an active order.")
            return redirect("core:shop")

        if order.billing_address:
            context = {
                'order': order,
                'DISPLAY_COUPON_FORM': False
            }
            return render(self.request, "payment.html", context)
        else:
            messages.warning(self.request, "You have not added a billing address.")
            return redirect("core:checkout")

    def post(self, *args, **kwargs):
        try:
            order = Order.objects.get(user=self.request.user, ordered=False)
        except Order.DoesNotExist:
            messages.error(self.request, "You do not have an active order.")
            return redirect("core:shop")

        token = self.request.POST.get('stripeToken')
        amount = int(order.get_total() * 100)
        try:
            charge = stripe.Charge.create(
                amount=amount,  # cents
                currency="usd",
                source=token
            )
            # create the payment
            payment = Payment()
            payment.stripe_charge_id = charge['id']
            payment.user = self.request.user
            payment.amount = order.get_total()
            payment.save()

            # assign the payment to the order
            order.ordered = True
            order.payment = payment
            # assign ref code
            order.ref_code = create_ref_code()
            order.save()

            messages.success(self.request, "Order was successful")
            return redirect("/")

        except stripe.error.CardError as e:
            body = e.json_body
            err = body.get('error', {})
            messages.error(self.request, f"{err.get('message')}")
            return redirect("/")

        except stripe.error.RateLimitError:
            messages.error(self.request, "Rate limit error — please try again.")
            return redirect("/")

        except stripe.error.InvalidRequestError:
            messages.error(self.request, "Invalid parameters to payment gateway.")
            return redirect("/")

        except stripe.error.AuthenticationError:
            messages.error(self.request, "Payment authentication failed.")
            return redirect("/")

        except stripe.error.APIConnectionError:
            messages.error(self.request, "Network error while connecting to payment gateway.")
            return redirect("/")

        except stripe.error.StripeError:
            messages.error(self.request, "An error occurred. Please try again or contact support.")
            return redirect("/")

        except Exception as e:
            # log exception server-side in real app
            messages.error(self.request, "A serious error occurred. We were notified.")
            return redirect("/")


class HomeView(ListView):
    template_name = "index.html"
    queryset = Item.objects.filter(is_active=True)
    context_object_name = 'items'


class OrderSummaryView(LoginRequiredMixin, View):
    def get(self, *args, **kwargs):
        try:
            order = Order.objects.get(user=self.request.user, ordered=False)
            context = {
                'object': order
            }
            return render(self.request, 'order_summary.html', context)
        except ObjectDoesNotExist:
            messages.error(self.request, "You do not have an active order")
            return redirect("/")


class ShopView(ListView):
    model = Item
    paginate_by = 6
    template_name = "shop.html"


class ItemDetailView(DetailView):
    model = Item
    template_name = "product-detail.html"


class CategoryView(View):
    def get(self, *args, **kwargs):
        category = get_object_or_404(Category, slug=self.kwargs.get('slug'))
        items = Item.objects.filter(category=category, is_active=True)
        context = {
            'object_list': items,
            'category_title': category,
            'category_description': category.description,
            'category_image': category.image
        }
        return render(self.request, "category.html", context)


class CheckoutView(LoginRequiredMixin, View):
    """
    Handles GET (render checkout form) and POST (process checkout form).
    Uses LoginRequiredMixin so `request.user` is always an authenticated user.
    """

    def get(self, request, *args, **kwargs):
        try:
            order = Order.objects.get(user=request.user, ordered=False)
        except Order.DoesNotExist:
            messages.info(request, "You do not have an active order")
            return redirect("core:shop")

        form = CheckoutForm()
        context = {
            'form': form,
            'couponform': CouponForm(),
            'order': order,
            'DISPLAY_COUPON_FORM': True
        }
        return render(request, "checkout.html", context)

    def post(self, request, *args, **kwargs):
        form = CheckoutForm(request.POST or None)
        try:
            order = Order.objects.get(user=request.user, ordered=False)
        except Order.DoesNotExist:
            messages.error(request, "You do not have an active order")
            return redirect("core:shop")

        # if form invalid, re-render checkout page showing errors
        if not form.is_valid():
            context = {
                'form': form,
                'couponform': CouponForm(),
                'order': order,
                'DISPLAY_COUPON_FORM': True
            }
            return render(request, "checkout.html", context)

        # form is valid -> extract cleaned data
        street_address = form.cleaned_data.get('street_address')
        apartment_address = form.cleaned_data.get('apartment_address')
        country = form.cleaned_data.get('country')
        postal_code = form.cleaned_data.get('zip')
        payment_option = form.cleaned_data.get('payment_option')

        # If using django-countries CountryField, `country` could be a Country object.
        if hasattr(country, 'code'):
            country_value = country.code
        else:
            country_value = str(country) if country is not None else ''

        # create billing address
        billing_address = BillingAddress.objects.create(
            user=request.user,
            street_address=street_address,
            apartment_address=apartment_address,
            country=country_value,
            zip=postal_code,
            address_type='B'
        )

        # attach billing address to order
        order.billing_address = billing_address
        order.save()

        # redirect to the selected payment option
        if payment_option == 'S':
            return redirect(reverse('core:payment', kwargs={'payment_option': 'stripe'}))
        elif payment_option == 'P':
            return redirect(reverse('core:payment', kwargs={'payment_option': 'paypal'}))
        else:
            messages.warning(request, "Invalid payment option selected")
            return redirect('core:checkout')


@login_required
def add_to_cart(request, slug):
    item = get_object_or_404(Item, slug=slug)
    order_item, created = OrderItem.objects.get_or_create(
        item=item,
        user=request.user,
        ordered=False
    )
    order_qs = Order.objects.filter(user=request.user, ordered=False)
    if order_qs.exists():
        order = order_qs[0]
        if order.items.filter(item__slug=item.slug).exists():
            order_item.quantity += 1
            order_item.save()
            messages.info(request, "Item quantity was updated.")
            return redirect("core:order-summary")
        else:
            order.items.add(order_item)
            messages.info(request, "Item was added to your cart.")
            return redirect("core:order-summary")
    else:
        ordered_date = timezone.now()
        order = Order.objects.create(
            user=request.user, ordered_date=ordered_date)
        order.items.add(order_item)
        messages.info(request, "Item was added to your cart.")
    return redirect("core:order-summary")


@login_required
def remove_from_cart(request, slug):
    item = get_object_or_404(Item, slug=slug)
    order_qs = Order.objects.filter(
        user=request.user,
        ordered=False)
    if order_qs.exists():
        order = order_qs[0]
        # check if the order item is in the order
        if order.items.filter(item__slug=item.slug).exists():
            order_item = OrderItem.objects.filter(
                item=item,
                user=request.user,
                ordered=False
            )[0]
            order.items.remove(order_item)
            messages.info(request, "Item was removed from your cart.")
            return redirect("core:order-summary")
        else:
            messages.info(request, "Item was not in your cart.")
            return redirect("core:product", slug=slug)
    else:
        messages.info(request, "You don't have an active order.")
        return redirect("core:product", slug=slug)


@login_required
def remove_single_item_from_cart(request, slug):
    item = get_object_or_404(Item, slug=slug)
    order_qs = Order.objects.filter(
        user=request.user,
        ordered=False)
    if order_qs.exists():
        order = order_qs[0]
        # check if the order item is in the order
        if order.items.filter(item__slug=item.slug).exists():
            order_item = OrderItem.objects.filter(
                item=item,
                user=request.user,
                ordered=False
            )[0]
            if order_item.quantity > 1:
                order_item.quantity -= 1
                order_item.save()
            else:
                order.items.remove(order_item)
            messages.info(request, "This item quantity was updated.")
            return redirect("core:order-summary")
        else:
            messages.info(request, "Item was not in your cart.")
            return redirect("core:product", slug=slug)
    else:
        messages.info(request, "You don't have an active order.")
        return redirect("core:product", slug=slug)


def get_coupon(request, code):
    try:
        coupon = Coupon.objects.get(code=code)
        return coupon
    except ObjectDoesNotExist:
        # caller will handle messaging/redirects
        return None


class AddCouponView(View):
    def post(self, *args, **kwargs):
        form = CouponForm(self.request.POST or None)
        if form.is_valid():
            code = form.cleaned_data.get('code')
            try:
                order = Order.objects.get(user=self.request.user, ordered=False)
            except Order.DoesNotExist:
                messages.info(self.request, "You do not have an active order")
                return redirect("core:checkout")

            coupon = get_coupon(self.request, code)
            if coupon is None:
                messages.info(self.request, "This coupon does not exist")
                return redirect("core:checkout")

            order.coupon = coupon
            order.save()
            messages.success(self.request, "Successfully added coupon")
            return redirect("core:checkout")

        # if form invalid, show checkout with errors
        messages.error(self.request, "Invalid coupon form submission")
        return redirect("core:checkout")


class RequestRefundView(View):
    def get(self, *args, **kwargs):
        form = RefundForm()
        context = {
            'form': form
        }
        return render(self.request, "request_refund.html", context)

    def post(self, *args, **kwargs):
        form = RefundForm(self.request.POST or None)
        if not form.is_valid():
            messages.error(self.request, "Invalid form submission")
            return redirect("core:request-refund")

        ref_code = form.cleaned_data.get('ref_code')
        message = form.cleaned_data.get('message')
        email = form.cleaned_data.get('email')
        # edit the order
        try:
            order = Order.objects.get(ref_code=ref_code)
            order.refund_requested = True
            order.save()

            # store the refund
            refund = Refund()
            refund.order = order
            refund.reason = message
            refund.email = email
            refund.save()

            messages.info(self.request, "Your request was received")
            return redirect("core:request-refund")

        except ObjectDoesNotExist:
            messages.info(self.request, "This order does not exist")
            return redirect("core:request-refund")
