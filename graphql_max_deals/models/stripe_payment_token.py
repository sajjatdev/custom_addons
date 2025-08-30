from odoo import api,fields,models

class StripePaymentToken(models.Model):
    _name = "stripe.card.save"

    _description = "Stripe Payment token"

    partner_id = fields.Many2one(string="Partner", comodel_name='res.users', required=True)
    brand = fields.Char(string="Brand")
    stripe_id = fields.Char(string="Stripe Id")
    exp_month = fields.Char(string="Exp month")
    exp_year = fields.Char(string="Exp year")
    last4 = fields.Char(string="Last4")
