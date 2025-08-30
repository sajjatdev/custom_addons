# -*- coding: utf-8 -*-
# Copyright 2024 ERPGAP/PROMPTEQUATION LDA
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl).

import graphene
from graphql import GraphQLError
from odoo.http import request
from odoo import _

from odoo.addons.graphql_max_deals.schemas.objects import (
    SortEnum, OrderStage, InvoiceStatus, Order, ShippingMethod,
    get_document_with_check_access,
    get_document_count_with_check_access
)


def get_search_order(sort):
    sorting = ''
    for field, val in sort.items():
        if sorting:
            sorting += ', '
        sorting += '%s %s' % (field, val.value)

    # Add id as last factor, so we can consistently get the same results
    if sorting:
        sorting += ', id ASC'
    else:
        sorting = 'id ASC'

    return sorting


class OrderFilterInput(graphene.InputObjectType):
    stages = graphene.List(OrderStage)
    invoice_status = graphene.List(InvoiceStatus)


class OrderSortInput(graphene.InputObjectType):
    id = SortEnum()
    date_order = SortEnum()
    name = SortEnum()
    state = SortEnum()


class Orders(graphene.Interface):
    orders = graphene.List(Order)
    total_count = graphene.Int(required=True)


class OrderList(graphene.ObjectType):
    class Meta:
        interfaces = (Orders,)


class OrderQuery(graphene.ObjectType):
    order = graphene.Field(
        Order,
        required=True,
        id=graphene.Int(),
        lang = graphene.String(default_value="en_US"),
    )
    orders = graphene.Field(
        Orders,
        filter=graphene.Argument(OrderFilterInput, default_value={}),
        current_page=graphene.Int(default_value=1),
        page_size=graphene.Int(default_value=10),
        sort=graphene.Argument(OrderSortInput, default_value={}),
        lang = graphene.String(default_value="en_US"),
    )
    delivery_methods = graphene.List(
        graphene.NonNull(ShippingMethod),
        lang = graphene.String(default_value="en_US"),
    )

    @staticmethod
    def resolve_order(self, info, id,lang):
        SaleOrder = info.context['env']['sale.order'].with_context(lang=lang)
        error_msg = 'Sale Order does not exist.'
        order = get_document_with_check_access(SaleOrder, [('id', '=', id)], error_msg=error_msg)
        if not order:
            raise GraphQLError(_(error_msg))
        return order.sudo()

    @staticmethod
    def resolve_orders(self, info, filter, current_page, page_size, sort,lang):
        env = info.context["env"]
        user = request.env.user
        partner = user.partner_id
        sort_order = get_search_order(sort)
        domain = [
            ('message_partner_ids', 'child_of', [partner.commercial_partner_id.id]),
        ]

        # Filter by stages or default to sales and done
        if filter.get('stages', False):
            stages = [stage.value for stage in filter['stages']]
            domain += [('state', 'in', stages)]
        else:
            domain += [('state', 'in', ['sale', 'done'])]

        # Filter by invoice status
        if filter.get('invoice_status', False):
            invoice_status = [invoice_status.value for invoice_status in filter['invoice_status']]
            domain += [('invoice_status', 'in', invoice_status)]

        # First offset is 0 but first page is 1
        if current_page > 1:
            offset = (current_page - 1) * page_size
        else:
            offset = 0

        SaleOrder = env["sale.order"].with_context(lang=lang)
        orders = get_document_with_check_access(SaleOrder, domain, sort_order, page_size, offset,
                                                error_msg='Sale Order does not exist.')
        total_count = get_document_count_with_check_access(SaleOrder, domain)
        return OrderList(orders=orders and orders.sudo() or orders, total_count=total_count)

    @staticmethod
    def resolve_delivery_methods(self, info,lang):
        """ Get all shipping/delivery methods """
        env = info.context['env']
        website = env['website'].get_current_website()
        order = website.sale_get_order()
        if order:
            return order._get_delivery_methods()
        return env['delivery.carrier'].with_context(lang=lang)


class ApplyCoupons(graphene.Interface):
    order = graphene.Field(Order)
    error = graphene.String()


class ApplyCouponList(graphene.ObjectType):
    class Meta:
        interfaces = (ApplyCoupons,)


class ApplyCoupon(graphene.Mutation):
    class Arguments:
        promo = graphene.String()

    Output = ApplyCouponList

    @staticmethod
    def mutate(self, info, promo):
        env = info.context["env"]
        website = env['website'].get_current_website()
        order = website.sale_get_order(force_create=1)

        coupon_status = order._try_apply_code(promo)
        if 'error' in coupon_status:
            raise GraphQLError(coupon_status['error'])

        # Apply Coupon
        order._update_programs_and_rewards()
        order._auto_apply_rewards()
        order.action_open_reward_wizard()

        error = coupon_status.get('error') or coupon_status.get('not_found')

        return ApplyCouponList(order=order, error=error)


class ApplyGiftCards(graphene.Interface):
    order = graphene.Field(Order)
    error = graphene.String()


class ApplyGiftCardList(graphene.ObjectType):
    class Meta:
        interfaces = (ApplyGiftCards,)


class ApplyGiftCard(graphene.Mutation):
    class Arguments:
        promo = graphene.String()

    Output = ApplyGiftCardList

    @staticmethod
    def mutate(self, info, promo):
        env = info.context["env"]
        website = env['website'].get_current_website()
        order = website.sale_get_order(force_create=1)

        gift_card_status = order._try_apply_code(promo)
        if 'error' in gift_card_status:
            raise GraphQLError(gift_card_status['error'])

        # Apply Coupon
        order._update_programs_and_rewards()
        order._auto_apply_rewards()
        order.action_open_reward_wizard()

        error = gift_card_status.get('error') or gift_card_status.get('not_found')

        return ApplyGiftCardList(order=order, error=error)


class UpdateShippingPrice(graphene.Interface):
    order = graphene.Field(Order)
    success = graphene.Boolean()
    message = graphene.String()


class UpdateShippingPriceList(graphene.ObjectType):
    class Meta:
        interfaces = (UpdateShippingPrice,)


class UpdateShippingPriceMutation(graphene.Mutation):
    class Arguments:
        new_price = graphene.Float(required=True)

    Output = UpdateShippingPriceList

    @staticmethod
    def mutate(self, info, new_price):
        env = info.context["env"]
        website = env['website'].get_current_website()
        order = website.sale_get_order(force_create=1)

        if not order:
            return UpdateShippingPriceList(
                order=None,
                success=False,
                message="No current order found"
            )

        # Find the shipping line (delivery line)
        shipping_line = order.order_line.filtered(lambda l: l.is_delivery)

        if not shipping_line:
            return UpdateShippingPriceList(
                order=order.sudo(),
                success=False,
                message="No shipping line found in this order"
            )

        if len(shipping_line) > 1:
            return UpdateShippingPriceList(
                order=order.sudo(),
                success=False,
                message="Multiple shipping lines found - cannot determine which to update"
            )

        # Update the price
        try:
            shipping_line.sudo().write({
                'price_unit': new_price,
                'price_subtotal': new_price,
                'price_total': new_price * (
                        1 + (shipping_line.tax_id.amount / 100)) if shipping_line.tax_id else new_price
            })

            return UpdateShippingPriceList(
                order=order.sudo(),
                success=True,
                message="Shipping price updated successfully"
            )

        except Exception as e:
            return UpdateShippingPriceList(
                order=order.sudo(),
                success=False,
                message=str(e)
            )


class SetAramexLabelUrl(graphene.Interface):
    order = graphene.Field(Order)
    success = graphene.Boolean()
    message = graphene.String()


class SetAramexLabelUrlList(graphene.ObjectType):
    class Meta:
        interfaces = (SetAramexLabelUrl,)


class SetAramexLabelUrlMutation(graphene.Mutation):
    class Arguments:
        order_id = graphene.Int(required=True)
        label_url = graphene.String(required=True)

    Output = SetAramexLabelUrlList

    @staticmethod
    def mutate(self, info, order_id, label_url):
        env = info.context["env"]
        SaleOrder = env["sale.order"]
        error_msg = 'Sale Order does not exist.'

        # Get the order with access checks
        order = get_document_with_check_access(SaleOrder, [('id', '=', order_id)], error_msg=error_msg)
        if not order:
            raise GraphQLError(_(error_msg))

        try:
            # Update the aramex_label_url field
            order.sudo().write({
                'aramex_label_url': label_url
            })

            return SetAramexLabelUrlList(
                order=order.sudo(),
                success=True,
                message="Aramex label URL updated successfully"
            )

        except Exception as e:
            return SetAramexLabelUrlList(
                order=order.sudo(),
                success=False,
                message=str(e)
            )


class OrderMutation(graphene.ObjectType):
    apply_coupon = ApplyCoupon.Field(description='Apply Coupon')
    apply_gift_card = ApplyGiftCard.Field(description='Apply Gift Card')
    update_shipping_price = UpdateShippingPriceMutation.Field(description='Update shipping method price')
    set_aramex_label_url = SetAramexLabelUrlMutation.Field(description='Set Aramex shipping label URL')
