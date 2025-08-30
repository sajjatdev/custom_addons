# -*- coding: utf-8 -*-
# Copyright 2024 ERPGAP/PROMPTEQUATION LDA
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl).

import graphene
from graphene.types import generic
from graphql import GraphQLError
from odoo import _
from odoo.http import request
from odoo.osv import expression
from odoo.tools import format_amount

from odoo.addons.payment import utils as payment_utils
from odoo.addons.graphql_max_deals.schemas.objects import PaymentProvider, PaymentTransaction, PaymentStatus 
from odoo.addons.graphql_max_deals.schemas.shop import Cart, CartData
from odoo.addons.website_sale.controllers.main import PaymentPortal


class PaymentQuery(graphene.ObjectType):
    payment_provider = graphene.Field(
        PaymentProvider,
        required=True,
        id=graphene.Int(),
    )
    payment_providers = graphene.List(
        graphene.NonNull(PaymentProvider),
    )
    payment_confirmation = graphene.Field(
        PaymentStatus,
        reference=graphene.String(default_value=None)
    )

    @staticmethod
    def resolve_payment_provider(self, info, id):
        env = info.context["env"]
        PaymentProvider = env['payment.provider'].sudo()
        domain = [
            ('id', '=', id),
            ('state', 'in', ['enabled', 'test']),
        ]

        payment_provider = PaymentProvider.search(domain, limit=1)
        if not payment_provider:
            raise GraphQLError(_('Payment provider does not exist.'))
        return payment_provider

    @staticmethod
    def resolve_payment_providers(self, info):
        env = info.context["env"]

        website = env['website'].get_current_website()
        order = website.sale_get_order()

        domain = expression.AND([
            ['&', ('state', 'in', ['enabled', 'test']), ('company_id', '=', order.company_id.id)],
            ['|', ('website_id', '=', False), ('website_id', '=', website.id)],
            ['|', ('available_country_ids', '=', False), ('available_country_ids', 'in', [order.partner_id.country_id.id])]
        ])
        return env['payment.provider'].sudo().search(domain)


    @staticmethod
    def resolve_payment_confirmation(self, info, reference):
        env = info.context["env"]
        PaymentTransaction = env['payment.transaction']

        # payment: post-process transactions cronjob run
        cron_job = env['ir.cron'].sudo().browse(13)
        if cron_job.exists():
            cron_job.method_direct_trigger()

        if reference:
            payment_transaction = PaymentTransaction.sudo().search([('reference', '=', reference)], limit=1)
        else:
            payment_transaction = None

        if not payment_transaction:
            raise GraphQLError(_('Payment Transaction does not exist.'))
        return payment_transaction


class MakeGiftCardPayment(graphene.Mutation):
    done = graphene.Boolean()

    @staticmethod
    def mutate(self, info):
        env = info.context["env"]
        website = env['website'].get_current_website()
        order = website.sale_get_order()
        tx = order.get_portal_last_transaction()

        if order and not order.amount_total and not tx:
            order.with_context(send_email=True).action_confirm()
            return MakeGiftCardPayment(done=True)

        return MakeGiftCardPayment(done=False)


class PaymentMutation(graphene.ObjectType):
    make_gift_card_payment = MakeGiftCardPayment.Field(description='Pay the order only with gift card.')


