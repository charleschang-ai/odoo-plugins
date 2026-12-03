import re

import psycopg2
import pytz
from dateutil.relativedelta import relativedelta

from odoo import Command, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import clean_context, float_compare, mute_logger, plaintext2html
from odoo.tools.misc import get_lang

from odoo.addons.cux_excel_paste.models import paste_parsers as pp

from ..tools.chinese import english_date_to_iso, minguo_to_iso, to_simplified
from ..tools.languages import name_languages
from .smart_import_engine import PASTE_ENGINE, error_message

# Labels written before a value ("客户：", "PO Number:"), by role, compared
# without case, spaces and punctuation (see label_key).
LABELS = {
    # the title of a document that has one (the "quotation plan" of an opportunity)
    "title": """项目名称 项目 主题 标题 报价方案 方案名称 商机名称 机会名称 销售机会 询价主题 询价项目 采购项目
        subject project projectname title opportunity opportunityname topic""",
    "customer": """客户 客户名称 客户全称 购货单位 购买方 买方 需方 甲方 订货单位 订购方 订购单位 采购方 采购单位
        收货单位 customer customername billto soldto buyer client purchaser 致 to attn invoiceto
        customerinformation purchasedby orderedby 客户全名 买受人 订购人 买家 billingaddress invoiceaddress
        invoicingaddress invoicingandshippingaddress 开票地址 开票与送货地址 发票地址""",
    "vendor": """供应商 供应商名称 供应商全称 供方 卖方 销售方 乙方 供货单位 供货方 报价单位 报价方 vendor
        vendorname supplier suppliername seller from manufacturer exporter 制造商 出卖人 卖方名称 卖家""",
    "ref": """订单号 订单编号 采购单号 采购订单号 采购单编号 单号 单据号 单据编号 编号 合同号 合同编号
        报价单号 报价编号 报价单编号 po pono ponumber po# purchaseorder purchaseorderno ordernumber orderno
        order quotationno quotationnumber quoteno quotenumber quotation reference ref yourref ourref
        customerpo customerpono purchaseordernumber pono ponum refno referenceno referencenumber docno
        documentno documentnumber contractno contractnumber orderref orderreference quoteref 采购编号
        订购单号 订货单号 客户订单号 询价单号 yourreference yourorderreference customerreference
        customerref vendorreference 您的参考 您的订单参考 客户参考 客户参考号 订单参考 参考号 供应商参考""",
    "date": """日期 下单日期 订单日期 订货日期 报价日期 开单日期 制单日期 签订日期 采购日期 date podate orderdate
        quotationdate quotedate issuedate dateissued dateoforder orderedon docdate documentdate
        dateofissue 订购日期 订货日期 报价时间 报价单日期 单据日期 dateordered orderconfirmationdate
        询价日期 询价时间 询价单日期 inquirydate enquirydate rfqdate requestdate""",
    "delivery": """交货日期 交期 要求交期 交货期 到货日期 送货日期 需求日期 要求到货日期 deliverydate delivery
        requireddate requesteddate shipdate duedate needby needbydate deliveryby shipby eta
        requesteddeliverydate expecteddelivery expecteddeliverydate deliverytime 需求交期 交货时间
        到货时间 送货日期 预计交期 expectedarrival expecteddate arrivaldate 预计到达 预计到货 预计日期
        预计到货日期 到货日 计划日期 scheduleddate receiptdate""",
    "note": "备注 说明 附注 注 注意事项 特别说明 remark remarks note notes comment comments memo instructions specialinstructions",
    "payment": """付款方式 付款条件 结算方式 付款条款 付款期限 账期 结算条件 收款方式 paymentterms payment terms
        paymentterm termsofpayment paymentcondition paymentconditions""",
    "validity": """有效期 报价有效期 有效期至 有效日期 有效至 报价有效期限 报价有效 有效期限 validuntil validity
        validtill expirydate expirationdate expiry quotevalidity offervalidity quotationvalidity validfor
        expiration 到期 到期日 到期日期 报价到期""",
    # the date until which an order can be placed (a request for quotation)
    "deadline": """orderdeadline quotationdeadline rfqdeadline deadline 订购截止日期 订单截止日期 下单截止日期 截止日期
        订购截止 报价截止日期 报价截止 回复截止日期 询价截止日期 quotedeadline replyby responsedeadline biddeadline
        quoteduedate""",
    "user": """业务员 销售员 销售代表 业务代表 业务 跟单员 销售 销售人员 salesperson salesrep
        salesrepresentative accountmanager salesman""",
    # the person of the buying side, and a contact that can be of either side
    "buyer": "采购员 采购代表 采购人员 采购负责人 purchaserepresentative purchasingagent purchasingofficer",
    "contact": "contact contactperson 联系人 联络人 经办人",
    "currency": "币种 币别 货币 币制 结算币种 结算货币 交易币种 currency curr",
    # details of the other party, kept with it when it is created
    "address": "地址 公司地址 联系地址 注册地址 通讯地址 单位地址 address addr companyaddress",
    "phone": "电话 联系电话 电话号码 手机 手机号 座机 tel telephone phone phoneno mobile cell 电话传真",
    "email": "邮箱 电子邮箱 电子邮件 邮件 email e-mail mail emailaddress",
    "vat": """税号 纳税人识别号 统一社会信用代码 信用代码 税务登记号 统一编号 统编 vat vatno vatnumber taxid
        taxno taxnumber tin gst gstno ein abn""",
    "incoterm": """贸易条款 贸易术语 价格条款 价格条件 交货条款 交货条件 成交方式 incoterm incoterms tradeterms
        deliveryterms priceterms termsofdelivery shippingterms 国际贸易术语 贸易条件""",
}

# Key fields of a document, by role: the first of these fields that the
# model has, writable, is used (sales orders, purchase orders, invoices and
# custom documents name them differently).
ROLE_FIELDS = {
    # only where the handler names the field ("name" of an order is its number)
    "title": [],
    "date": ["date_order", "invoice_date", "date"],
    "validity": ["validity_date"],
    "deadline": [],
    "delivery": ["commitment_date", "date_planned", "delivery_date", "scheduled_date"],
    "ref": ["client_order_ref", "partner_ref", "ref"],
    "payment": ["payment_term_id", "invoice_payment_term_id"],
    "user": ["user_id", "invoice_user_id"],
    "currency": ["currency_id", "pricelist_id"],
    "incoterm": ["incoterm", "incoterm_id", "invoice_incoterm_id"],
}
ROLE_ORDER = ["title", "ref", "date", "validity", "deadline", "delivery", "payment", "currency", "incoterm", "user"]

# currency names and symbols -> ISO code
CURRENCY_WORDS = {
    "人民币": "CNY", "rmb": "CNY", "cny": "CNY", "元": "CNY", "人民币元": "CNY", "￥": "CNY", "¥": "CNY",
    "美元": "USD", "美金": "USD", "usd": "USD", "us$": "USD", "$": "USD", "us dollar": "USD",
    "港币": "HKD", "港元": "HKD", "港幣": "HKD", "hkd": "HKD", "hk$": "HKD",
    "欧元": "EUR", "歐元": "EUR", "eur": "EUR", "€": "EUR", "euro": "EUR",
    "日元": "JPY", "日圆": "JPY", "jpy": "JPY", "英镑": "GBP", "gbp": "GBP", "£": "GBP",
    "新台币": "TWD", "新台幣": "TWD", "台币": "TWD", "台幣": "TWD", "ntd": "TWD", "nt$": "TWD", "twd": "TWD",
    "澳元": "AUD", "aud": "AUD", "加元": "CAD", "cad": "CAD", "新加坡元": "SGD", "sgd": "SGD",
    "韩元": "KRW", "krw": "KRW", "瑞士法郎": "CHF", "chf": "CHF",
}
_CURRENCY_IN_TITLE_RE = re.compile(r"[(（\[【]\s*([A-Za-z]{3}|[^)）\]】]{1,4})\s*[)）\]】]")
_DAYS_RE = re.compile(r"(\d{1,3})\s*(?:个)?\s*(?:天|日|days?|d\b)", re.IGNORECASE)
_NET_DAYS_RE = re.compile(r"\bnet\s*(\d{1,3})\b|(\d{1,3})\s*days?\s*net", re.IGNORECASE)
_IMMEDIATE_RE = re.compile(r"立即|即付|现结|现金|款到发货|预付|immediate|cash|prepaid|in advance", re.IGNORECASE)

_LABEL_RE = re.compile(
    r"(?:^|(?<=[\s　,，;；|]))"
    r"([A-Za-z][A-Za-z .#/&']{0,24}?(?:\s*\([^)]{0,15}\))?"
    r"|[一-鿿][一-鿿 ]{0,9}?(?:[（(][^）)]{0,10}[）)])?)\s*[：:]"
)
# "Quotation # S00012", "Purchase Order PO-2026-001", "采购订单 PO20261122": the
# number of the document in its title
_DOC_TITLE_RE = re.compile(
    r"^\s*(?P<type>(?:pro\s*forma\s+|sales?\s+|purchase\s+)?"
    r"(?:request\s+for\s+quotation|quotation|quote|order|invoice|rfq)"
    r"|[\u4e00-\u9fff]{0,4}(?:报价单|询价单|询价|订单|采购单|订货单|订购单|合同|发票|销售单)[\u4e00-\u9fff]{0,2})"
    r"\s*(?:#|no\.?|number|№|编号|单号|号)?\s*[:：]?\s*(?P<number>[A-Za-z]{0,8}[-/]?\d[\w\-/.]{1,30})\s*$",
    re.IGNORECASE,
)
# a line naming a company
_COMPANY_RE = re.compile(
    r"有限公司|有限责任公司|股份|公司|集团|商行|经营部|工厂|制造厂|事务所|合作社|"
    r"\b(?:co\.?|ltd\.?|limited|inc\.?|incorporated|llc|corp\.?|corporation|company|gmbh|pte\.?|plc|pty|"
    r"group|trading|enterprises?|industries|international|holdings?)(?=[\s.,)]|$)",
    re.IGNORECASE,
)
# amounts written with their currency: "$ 350.00", "US$1,200", "350.00 EUR"
_MONEY_RE = re.compile(
    r"(?:^|\s)(US\$|HK\$|NT\$|RMB|[A-Z]{3}|[$¥￥€£₩])\s?\d[\d,]*(?:\.\d+)?\s*$"
    r"|^\s*\d[\d,]*(?:\.\d+)?\s?(RMB|[A-Z]{3}|[$¥￥€£₩元])\s*$"
)
# dates written with numbers only: day or month first?
_NUMERIC_DATE_RE = re.compile(r"(?<![\d/.\-])(\d{1,2})([/.\-])(\d{1,2})\2(\d{4}|\d{2})(?![\d/.\-])")
_USA_RE = re.compile(r"\b(?:USA|U\.S\.A\.?|United States)\b")
# lines that are not notes: page numbers, subtotals and tax amounts
_NOISE_LINE_RE = re.compile(
    r"^\s*(?:page|页|第)\s*[:：]?\s*\d+\s*(?:/|of|页|共)?.{0,12}$"
    r"|^\s*(?:untaxed\s+amount|sub\s*-?\s*total|tax(?:es)?\b|vat\b|gst\b|未税金额|不含税金额|税前金额|小计|税额|税金|增值税)"
    r".*\d[\d,.]*\s*$",
    re.IGNORECASE,
)
DETAIL_ROLES = ("address", "phone", "email", "vat")
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE_RE = re.compile(
    r"(?:tel|phone|mobile|电话|手机|t)\s*[:：.]?\s*(\+?\d[\d\s\-()]{5,20}\d)", re.IGNORECASE)
_PHONE_ONLY_RE = re.compile(r"^\+?\(?\d[\d\s\-()]{6,20}\d$")
_ZIP_RE = re.compile(r"^\d{4,6}$")
# what an address line has: a number, a separator, or the words of an address
_ADDRESS_HINT_RE = re.compile(r"\d|[,，]|[省市区县路街道号楼室镇村巷弄座栋层]")
COUNTRY_ALIASES = {"usa": "US", "us": "US", "uk": "GB", "prc": "CN", "中国大陆": "CN", "大陆": "CN",
                   "台湾": "TW", "香港": "HK", "澳门": "MO"}
_NAME_PUNCT_RE = r"[\s\.,，。()（）\-&'·_/]"
_NUMBER_IN_TEXT_RE = re.compile(r"[-+]?\d[\d,]*(?:\.\d+)?")
_BRACKETS_RE = re.compile(r"[(（\[【][^)）\]】]*[)）\]】]")
# types of the other fields of a document a "label: value" can fill
HEADER_EXTRA_TYPES = {"char", "text", "integer", "float", "monetary", "date", "datetime",
                      "selection", "many2one", "boolean"}
_TOTAL_RE = re.compile(
    r"^(?:[一-鿿]{0,4}(?:合计|总计|共计|总额|总金额)|(?:grand\s*|sub\s*)?total|amount\s*due|sum)",
    re.IGNORECASE,
)
# a price column with taxes included ("含税单价", "Price incl. VAT"), not
# "不含税单价" or "Price excl. tax"
_TAX_INCLUDED_RE = re.compile(
    r"(?<![不未])含税|价税|incl(?:uding|\.)?\s*(?:tax|vat|gst)|tax\s*incl|gross\s*price|brutto",
    re.IGNORECASE,
)


def label_key(text):
    """Key of a label: "甲方（需方）" is "甲方", "PO No." is "pono"."""
    text = re.sub(r"[(（\[【][^)）\]】]*[)）\]】]", "", to_simplified(text or ""))
    return re.sub(r"[\s.:：_\-#/'’]", "", text.casefold())


def name_key(text):
    return re.sub(_NAME_PUNCT_RE, "", (text or "").casefold())


LABEL_ROLES = {label_key(word): role for role, words in LABELS.items() for word in words.split()}


class CuxSmartImportEngine(models.AbstractModel):
    """Documents: one file becomes one order (sales order, purchase order).

    A document handler has, besides the candidates and synonyms of its lines::

        "document": {
            "line_model": "sale.order.line",
            "relation_field": "order_id",       # line -> order
            "partner_role": "customer",         # or "vendor": the other party
            "fields": {"ref": "client_order_ref", "delivery": "commitment_date"},
        }

    Above and below the table, "label: value" texts give the partner, the
    reference of the document, its dates and notes; the total row gives the
    total of the file, compared with the total of the order once created.
    """

    _inherit = "cux.smart.import.engine"

    # ------------------------------------------------------------------
    # Client information
    # ------------------------------------------------------------------

    @api.model
    def _cux_document_fields(self, model, doc):
        """``{role: field name}`` of the key fields of the document: the
        fields given by the handler, then the first field of ``ROLE_FIELDS``
        that the model has and that can be written."""
        Order = self.env[model]
        explicit = doc.get("fields", {})
        excluded = set(doc.get("exclude_roles", ()))
        result = {}
        for role in ROLE_ORDER:
            if role in excluded:
                continue
            names = [explicit[role]] if role in explicit else ROLE_FIELDS.get(role, [])
            for fname in names:
                field = Order._fields.get(fname)
                if field and not field.readonly and field.type in ("char", "text", "date", "datetime", "many2one"):
                    result[role] = fname
                    break
        return result

    @api.model
    def _cux_document_info(self, model, handler):
        doc = handler.get("document")
        if not doc:
            return False
        Order = self.env[model]
        roles = []
        for role, fname in self._cux_document_fields(model, doc).items():
            field = Order._fields[fname]
            label = field._description_string(self.env)
            if role == "currency" and fname == "pricelist_id":
                label = self.env._("Currency (pricelist)")
            roles.append({
                "role": role,
                "name": fname,
                "label": label,
                "type": field.type,
                "relation": field.comodel_name if field.type == "many2one" else False,
            })
        return {
            "partner_label": Order._fields["partner_id"]._description_string(self.env),
            "partner_role": doc.get("partner_role", "customer"),
            "fields": roles,
        }

    def _cux_is_info_row(self, row):
        """A row of labels of the document with their values on the next row
        ("Quotation Date | Expiration | Salesperson"): most of its cells are
        labels of the document, and it is not the row of the column titles."""
        cells = [cell.strip() for cell in row if cell.strip()]
        known = sum(1 for cell in cells if LABEL_ROLES.get(label_key(cell.rstrip(":： "))))
        return bool(cells) and known >= 2 and known * 2 > len(cells)

    # ------------------------------------------------------------------
    # Reading the document around its table
    # ------------------------------------------------------------------

    @api.model
    def _cux_extract_document(self, model, handler, rows, header_row):
        doc = handler.get("document") or {}
        # dates written "03/04/2026": the other dates of the file tell whether
        # the day or the month comes first
        self = self.with_context(cux_date_order=self._cux_date_order(rows))
        width = sum(1 for cell in rows[header_row] if cell.strip()) if header_row >= 0 else 0
        before = rows[:header_row] if header_row >= 0 else []
        after, total = [], False
        for row in rows[header_row + 1:]:
            filled = [cell for cell in row if cell.strip()]
            if not filled:
                continue
            if self._cux_is_total_row(row):
                if total is False:
                    total = self._cux_last_number(row)
                continue
            if len(filled) == 1 and width >= 3:
                after.append(row)
        items_before = self._cux_label_items(before)
        pairs_before = [(i["role"], i["label"], i["value"]) for i in items_before if i["kind"] == "pair"]
        titles = [i["text"] for i in items_before if i["kind"] == "free"]
        pairs_after, free_after = self._cux_label_pairs(after)
        notes, parties, party_pairs = [], {"customer": [], "vendor": []}, []
        extra = {}
        roles = self._cux_document_fields(model, doc)
        found = {}  # role -> {"label", "text"}
        header_fields = None
        aliases = doc.get("role_aliases") or {}
        selling = doc.get("partner_role", "customer") == "customer"
        for role, label, value in pairs_before + pairs_after:
            if label_key(label) in ("page", "pageno", "页", "页码", "页次"):
                continue  # "Page: 1 / 1"
            role = aliases.get(role, role)
            if role in parties and self._cux_internal_user(value):
                # "Buyer: <one of our users>" is a person, not the other party
                role = "buyer" if role == "customer" else "user"
            # the person in charge is ours when on our side of the document:
            # the salesperson of a sale, the buyer of a purchase; a "contact"
            # when it is one of our users. The others are kept as notes.
            if role == "user" and not selling:
                role = "other"
            elif role == "buyer":
                role = "other" if selling else "user"
            elif role == "contact":
                role = "user" if self._cux_internal_user(value) else "other"
            if role in ("title",) and role not in roles:
                role = None  # "项目": maybe the label of a custom field of this document
            if role in parties:
                parties[role].append(value)
                party_pairs.append((role, label, value))
            elif role in roles and role not in found:
                found[role] = {"label": label, "text": value}
            elif role is None:
                # the label of another field of the document (a custom field
                # "项目号"...) and a valid value: that field is filled
                if header_fields is None:
                    header_fields = self._cux_header_fields(model, doc)
                item = self._cux_header_extra(model, header_fields, label, value)
                if item and item["name"] not in extra:
                    extra[item["name"]] = item
                else:
                    notes.append((label, value))
            else:
                notes.append((label, value))
        if "currency" in roles and "currency" not in found and header_row >= 0:
            # "Unit Price (USD)", "单价(元)": the currency of the table
            for cell in rows[header_row]:
                match = _CURRENCY_IN_TITLE_RE.search(cell or "")
                if match and self._cux_currency(match.group(1)):
                    found["currency"] = {"label": cell, "text": match.group(1), "inferred": True}
                    break
        if "currency" in roles and "currency" not in found:
            # "$ 350.00", "1,200.00 EUR": the currency of the amounts
            symbol = self._cux_money_symbol(rows[header_row + 1:] if header_row >= 0 else rows)
            if symbol:
                found["currency"] = {"label": "", "text": symbol, "inferred": True}
        own = self._cux_own_names()
        lines = [part.strip() for line in titles for part in line.split("\u3000\u3000") if part.strip()]
        # the number of the document in its title: the reference of the other
        # party, unless the document is one of ours
        for line in lines:
            match = _DOC_TITLE_RE.match(to_simplified(line))
            if not match or self._cux_date_text(match.group("number")):
                continue
            if "ref" in roles and "ref" not in found and not self._cux_issued_by_us(lines, own):
                found["ref"] = {"label": match.group("type").strip(), "text": match.group("number")}
            else:
                notes.append(("", line))
            break
        fields_found = self._cux_role_values(model, roles, found, notes)
        notes += [("", line) for line in free_after if not _NOISE_LINE_RE.match(to_simplified(line))]
        partner_role = doc.get("partner_role", "customer")
        partner = self._cux_document_partner(partner_role, parties, lines)
        # the other names written for the other party are kept as notes: the
        # "Buyer: <a person of the customer>" of a purchase order printed from
        # Odoo is not the customer (found in the address block)
        notes += [
            (label, value) for role, label, value in party_pairs
            if role == partner_role and not self._cux_names_partner(value, partner, own)
        ]
        # the address, phone, e-mail and tax ID written with the other party:
        # shown with it, and kept when it is created
        details, used = self._cux_partner_details(items_before, partner["text"], own)
        partner["details"] = details
        notes = [note for note in notes if note not in used]
        return {
            "partner": partner,
            # what is written in the file and goes to no field: [{label, value}]
            "infos": [{"label": label, "value": value} for label, value in notes],
            # dates (YYYY-MM-DD) and texts of the key fields that were read
            "values": {
                item["role"]: item["value"] for item in fields_found
                if item["value"] not in (None, False) and item["type"] != "many2one"
            },
            "fields": fields_found,
            "extra": list(extra.values()),
            "note": "\n".join(f"{label}: {value}" if label else value for label, value in notes),
            "total": total,
        }

    def _cux_role_values(self, model, roles, found, notes):
        """The key fields with the values read in the file:
        ``[{"role", "name", "label", "type", "relation", "text", "value", "display", "extra"}]``.
        A value that can't be used ("月结30天" without such payment terms) is
        kept as a note too: nothing written in the file is lost."""
        Order = self.env[model]
        result = []
        doc_date = None
        for role in sorted(roles, key=lambda r: 0 if r == "date" else 1):
            fname = roles[role]
            field = Order._fields[fname]
            item = {
                "role": role, "name": fname, "type": field.type,
                "label": field._description_string(self.env),
                "relation": field.comodel_name if field.type == "many2one" else False,
                "text": "", "value": None, "display": "", "extra": {},
            }
            if role == "currency" and fname == "pricelist_id":
                item["label"] = self.env._("Currency (pricelist)")
            source = found.get(role)
            if source:
                text = source["text"].strip()
                item["text"] = text
                # where the value comes from: "Quotation Date", "币种"... or a
                # guess ("$ 350.00": the currency of the amounts)
                item["source_label"] = source.get("label") or ""
                item["inferred"] = bool(source.get("inferred"))
                value, display, extra = self._cux_role_value(model, role, field, text, doc_date)
                item.update(value=value, display=display or "", extra=extra or {})
                if role == "date" and value:
                    doc_date = value
                if value in (None, False) and not source.get("inferred"):
                    notes.append((source["label"], text))
                if value in (None, False) and role == "user":
                    # the contact of the other party, not one of our users:
                    # kept in the notes, not shown as a salesperson to find
                    item["text"] = item["display"] = ""
            result.append(item)
        order = {role: index for index, role in enumerate(ROLE_ORDER)}
        return sorted(result, key=lambda item: order.get(item["role"], 99))

    def _cux_role_value(self, model, role, field, text, doc_date=None):
        """``(value, display, extra)`` of a key field from the text of the
        file; ``value`` is None when the text can't be used."""
        if field.type in ("char", "text"):
            return text, text, None
        if field.type in ("date", "datetime"):
            day = self._cux_date_text(text)
            if not day and role == "validity":
                # "报价有效期：30天", "Valid for 30 days": from the document date
                match = _DAYS_RE.search(text)
                if match:
                    base = fields.Date.to_date(doc_date) if doc_date else fields.Date.context_today(self)
                    day = fields.Date.to_string(base + relativedelta(days=int(match.group(1))))
            return (day, day, None) if day else (None, text, None)
        relation = field.comodel_name
        record, extra = None, None
        if relation == "res.currency":
            record = self._cux_currency(text)
        elif relation == "product.pricelist":
            currency = self._cux_currency(text)
            if currency:
                record = self.env["product.pricelist"].search([
                    ("currency_id", "=", currency.id),
                    ("company_id", "in", [False, self.env.company.id]),
                ], limit=1)
        elif relation == "account.payment.term":
            record = self._cux_payment_term(text)
        elif relation == "res.users":
            record = self._cux_internal_user(text)
        elif relation == "account.incoterms":
            record, location = self._cux_incoterm(text)
            if record and location and "incoterm_location" in self.env[model]._fields:
                extra = {"incoterm_location": location}
        else:
            match, found, _candidates = self._cux_paste()._cux_match_record(relation, text, None)
            record = found if match in ("alias", "exact", "fuzzy") else None
        if not record:
            return None, text, None
        return record.id, record.display_name, extra

    def _cux_internal_user(self, text):
        """The internal user of that very name, if there is exactly one."""
        name = (text or "").strip()
        if not name or len(name) > 60:
            return None
        users = self.env["res.users"].sudo().search([("share", "=", False), ("name", "=ilike", name)], limit=2)
        return users.sudo(False) if len(users) == 1 and users.name.casefold() == name.casefold() else None

    def _cux_money_symbol(self, rows):
        """The currency symbol or code most amounts of the rows are written with."""
        counts = {}
        for row in rows[:200]:
            for cell in row:
                match = _MONEY_RE.search(cell or "")
                if match:
                    symbol = match.group(1) or match.group(2)
                    counts[symbol] = counts.get(symbol, 0) + 1
        for symbol, _count in sorted(counts.items(), key=lambda item: -item[1]):
            if self._cux_currency(symbol):
                return symbol
        return None

    def _cux_currency(self, text):
        Currency = self.env["res.currency"]
        key = pp.clean(to_simplified(text or "")).lower()
        company_currency = self.env.company.currency_id
        if key and key == (company_currency.symbol or "").lower():
            return company_currency  # "$" of a company in Canadian dollars
        code = CURRENCY_WORDS.get(key) or (key.upper() if re.fullmatch(r"[a-z]{3}", key) else None)
        if not code:
            return None
        currency = Currency.search([("name", "=", code)], limit=1)
        return currency or None

    def _cux_payment_term(self, text):
        """The payment terms a text names: by name (any installed language),
        else by its number of days ("月结30天", "Net 30", "30 days net")."""
        Term = self.env["account.payment.term"]
        match, record, _candidates = self._cux_paste()._cux_match_record(Term._name, text, None)
        if match in ("alias", "exact") and record:
            return record
        simple = to_simplified(text)
        days = None
        net = _NET_DAYS_RE.search(simple)
        if net:
            days = int(net.group(1) or net.group(2))
        elif _DAYS_RE.search(simple):
            days = int(_DAYS_RE.search(simple).group(1))
        elif _IMMEDIATE_RE.search(simple):
            days = 0
        if days is None:
            return record if match == "fuzzy" else None
        for term in Term.search([("company_id", "in", [False, self.env.company.id])]):
            lines = term.line_ids
            if len(lines) == 1 and lines.nb_days == days and lines.value == "percent" \
                    and lines.value_amount == 100:
                return term
        return None

    def _cux_incoterm(self, text):
        """``(incoterm, location)`` of "FOB Shanghai", "CIF 汉堡", "EXW"."""
        Incoterm = self.env["account.incoterms"]
        match = re.match(r"\s*([A-Za-z]{3})\b[\s,，:：]*(.*)$", text or "")
        if match:
            incoterm = Incoterm.search([("code", "=ilike", match.group(1))], limit=1)
            if incoterm:
                return incoterm, match.group(2).strip()
        incoterm = Incoterm.search([("name", "=ilike", (text or "").strip())], limit=1)
        return (incoterm or None), ""

    def _cux_header_fields(self, model, doc):
        """``{label key: candidate}`` of the other fields of the document a
        "label: value" of the file can fill: any writable field, by its label
        in every installed language. Fields added by other modules or by
        Studio need no setup."""
        Order = self.env[model]
        reserved = {"partner_id", "name", "state", doc.get("line_field", "order_line"),
                    *self._cux_document_fields(model, doc).values()}
        cands = self._cux_paste_candidates(Order, [], all_fields=True, exclude=reserved)
        result = {}
        for cand in cands.values():
            if cand["type"] not in HEADER_EXTRA_TYPES:
                continue
            for term in cand.get("own_terms", ()):
                result.setdefault(term, cand)
        return result

    def _cux_header_extra(self, model, header_fields, label, value):
        cand = header_fields.get(pp.norm_header(_BRACKETS_RE.sub("", label)))
        if not cand:
            return False
        resolved = self._cux_paste().resolve(model, [[value]], [cand["name"]])
        cell = (resolved["rows"][0].get("cells") or {}).get("0") if resolved["rows"] else None
        if not cell or cell.get("status") != "ok" or cell.get("value") is None:
            return False  # "付款方式：月结30天" without such payment terms stays a note
        return {
            "name": cand["name"],
            "label": cand["label"],
            "value": cell["value"],
            "display": cell.get("display") or value,
        }

    def _cux_is_total_row(self, row):
        """A row giving the total: a short cell "合计", "价税合计", "Total
        (USD)"..., or a single cell "合计　　1,930.00"."""
        for cell in row:
            text = to_simplified(pp.clean(cell)).lower().rstrip(":：")
            if not text:
                continue
            words = _TOTAL_RE.match(text)
            if words and (len(text) <= 16 or _NUMBER_IN_TEXT_RE.search(text)):
                return True
        return False

    def _cux_last_number(self, row):
        numbers = _NUMBER_IN_TEXT_RE.findall(" ".join(row))
        for text in reversed(numbers):
            try:
                return pp.parse_number(text)[0]
            except ValueError:
                continue
        return False

    def _cux_label_pairs(self, rows):
        """``([(role, label, value)], [text lines without label])``.

        A label is followed by its value in the same cell ("客户：XX") or, when
        its cell ends with it, by the next filled cell of the row.
        """
        items = self._cux_label_items(rows)
        pairs = [(item["role"], item["label"], item["value"]) for item in items if item["kind"] == "pair"]
        free = [item["text"] for item in items if item["kind"] == "free"]
        return pairs, free

    def _cux_label_items(self, rows):
        """The "label: value" pairs and the lines without label of the rows,
        in their order: ``[{"kind": "pair", "row", "role", "label", "value"}]``
        and ``[{"kind": "free", "row", "text", "parts"}]`` where ``parts``
        are the texts of the line far apart (side by side blocks)."""
        items = []
        skip = set()
        for index, row in enumerate(rows):
            if index in skip:
                continue
            cells = [cell.strip() for cell in row]
            stacked = self._cux_stacked_pairs(cells, rows[index + 1] if index + 1 < len(rows) else None)
            if stacked:
                items += [{"kind": "pair", "row": index, "role": role, "label": label, "value": value}
                          for role, label, value in stacked]
                skip.add(index + 1)
                continue
            row_pairs, consumed = [], set()
            for col, text in enumerate(cells):
                if not text or col in consumed:
                    continue
                matches = list(_LABEL_RE.finditer(text))
                if not matches:
                    # a label alone in its cell, without colon, and its value
                    # in the next cell: "客户 | 上海XX公司", "Quotation | Q-001"
                    role = LABEL_ROLES.get(label_key(text)) if len(text) <= 30 else None
                    nxt = next((c for c in range(col + 1, len(cells)) if cells[c]), None)
                    if role and nxt is not None and nxt not in consumed and self._cux_plausible_value(role, cells[nxt]):
                        row_pairs.append((role, text, cells[nxt]))
                        consumed.update((col, nxt))
                    continue
                consumed.add(col)
                for position, match in enumerate(matches):
                    end = matches[position + 1].start() if position + 1 < len(matches) else len(text)
                    value = text[match.end():end].strip(" 　,，;；|")
                    if not value and position == len(matches) - 1:
                        nxt = next((c for c in range(col + 1, len(cells)) if cells[c]), None)
                        if nxt is not None and not _LABEL_RE.match(cells[nxt]):
                            value = cells[nxt]
                            consumed.add(nxt)
                    label = match.group(1).strip()
                    if value:
                        row_pairs.append((LABEL_ROLES.get(label_key(label)), label, value))
            if row_pairs:
                # the other cells of a row of labels: an unknown label and its
                # value ("Ship To | Warehouse 3"), or a text kept as it is
                rest = [col for col, text in enumerate(cells) if text and col not in consumed]
                while rest:
                    col = rest.pop(0)
                    text = cells[col]
                    label_like = len(text) <= 24 and not re.search(r"\d", text) and not _COMPANY_RE.search(text)
                    if label_like and rest:
                        row_pairs.append((None, text.rstrip(":： "), cells[rest.pop(0)]))
                    else:
                        items.append({"kind": "free", "row": index, "text": text, "parts": [text]})
                items += [{"kind": "pair", "row": index, "role": role, "label": label, "value": value}
                          for role, label, value in row_pairs]
            else:
                text = " ".join(cell for cell in cells if cell)
                if text:
                    parts = [part.strip() for cell in cells for part in cell.split("\u3000\u3000") if part.strip()]
                    items.append({"kind": "free", "row": index, "text": text, "parts": parts})
        return items

    def _cux_plausible_value(self, role, value):
        """Whether a text can be the value of a label found without colon: a
        title "Purchase Order" above a company name is not its reference."""
        if not value or len(value) > 80 or LABEL_ROLES.get(label_key(value.rstrip(":： "))):
            return False
        if _LABEL_RE.match(value):
            return False
        if role in ("ref", "date", "delivery", "validity", "deadline"):
            return bool(re.search(r"\d", value))
        return True

    def _cux_stacked_pairs(self, cells, below):
        """Labels printed in columns with their values on the next row:

            Your Reference | Quotation Date | Expiration | Salesperson
            PO-7788        | 11/20/2026     | 12/20/2026 | Mitchell Admin

        Most cells of the row are labels of a document (all of them when the
        row has one or two cells), or every cell ends with a colon.
        """
        if below is None:
            return []
        # (label, value below): cells holding several texts far apart (a PDF
        # without borders) are as many labels
        slots = []
        for col, text in enumerate(cells):
            value = below[col].strip() if col < len(below) else ""
            if not text:
                if value:
                    return []  # a value without a label above it
                continue
            parts = [part.strip() for part in text.split("\u3000\u3000") if part.strip()]
            values = [part.strip() for part in value.split("\u3000\u3000") if part.strip()]
            if len(parts) > 1 and len(parts) == len(values):
                slots += zip(parts, values)
            else:
                slots.append((text, value))
        if any(cell.strip() for cell in below[len(cells):]):
            return []
        labels = []
        for text, value in slots:
            bare = text.rstrip(":： ")
            if not bare or len(bare) > 30 or re.search(r"\d{2,}", bare) or re.search(r"[:：]", bare):
                return []
            labels.append((bare, LABEL_ROLES.get(label_key(bare)), bare != text, value))
        if not labels:
            return []
        known = sum(1 for _bare, role, _colon, _value in labels if role)
        colons = sum(1 for _bare, _role, colon, _value in labels if colon)
        if not (colons == len(labels) or (known and known * 2 >= len(labels))):
            return []
        if len(labels) <= 2 and known < len(labels) and colons < len(labels):
            return []
        if sum(1 for _bare, _role, _colon, value in labels if value) * 2 < len(labels):
            return []
        pairs = []
        for bare, role, _colon, value in labels:
            if not value:
                continue
            if not self._cux_plausible_value(role, value) and (role or len(labels) == 1):
                return []
            pairs.append((role, bare, value))
        return pairs

    def _cux_date_order(self, rows):
        """``"dmy"`` or ``"mdy"`` when the dates of the file tell which comes
        first ("20/11/2026" or "11/20/2026"), else a guess from the country,
        else ``None``."""
        dmy = mdy = 0
        usa = False
        for row in rows[:300]:
            for cell in row:
                if not cell:
                    continue
                for match in _NUMERIC_DATE_RE.finditer(cell):
                    first, second = int(match.group(1)), int(match.group(3))
                    if first > 12 >= second:
                        dmy += 1
                    elif second > 12 >= first:
                        mdy += 1
                usa = usa or bool(_USA_RE.search(cell))
        if dmy != mdy:
            return "dmy" if dmy > mdy else "mdy"
        return "mdy" if usa else None

    def _cux_numeric_date(self, text):
        """``YYYY-MM-DD`` of "11/20/2026" or "20.11.26", whatever the date
        format of the user: the order of the file, then of the user."""
        match = _NUMERIC_DATE_RE.fullmatch((text or "").strip())
        if not match:
            return False
        first, second, year = int(match.group(1)), int(match.group(3)), int(match.group(4))
        year += 2000 if year < 100 else 0
        order = None
        if first > 12 >= second:
            order = "dmy"
        elif second > 12 >= first:
            order = "mdy"
        if not order:
            order = self.env.context.get("cux_date_order")
        if not order:
            lang = get_lang(self.env)
            fmt = (lang.date_format or "").replace("-", "")
            order = "dmy" if fmt.startswith("%d") else "mdy" if fmt.startswith("%m") else None
        if not order:
            order = "mdy" if match.group(2) == "/" else "dmy"
        day, month = (first, second) if order == "dmy" else (second, first)
        try:
            return fields.Date.to_string(fields.Date.to_date(f"{year:04d}-{month:02d}-{day:02d}"))
        except ValueError:
            return False

    def _cux_date_text(self, text):
        """``YYYY-MM-DD`` of a date written in the file, or ``False``.
        Dates of the Minguo calendar of Taiwan ("115年11月27日") too."""
        known = minguo_to_iso(text) or english_date_to_iso(text) or self._cux_numeric_date(text)
        if known:
            return known
        lang = get_lang(self.env)
        try:
            return fields.Date.to_string(pp.parse_date(text, lang.date_format))
        except ValueError:
            return False

    # ------------------------------------------------------------------
    # Partner
    # ------------------------------------------------------------------

    def _cux_own_names(self):
        companies = self.env["res.company"].sudo().search([])
        names = set(companies.mapped("name")) | set(companies.partner_id.mapped("name"))
        return {name_key(name) for name in names if name}

    def _cux_is_own(self, text, own):
        key = name_key(text)
        return bool(key) and (key in own or any(len(name) >= 4 and name in key for name in own))

    def _cux_issued_by_us(self, lines, own):
        """Whether the first company named in the document is ours: the
        document is one of ours, its number is not the reference of the
        other party."""
        for line in lines[:8]:
            if self._cux_is_own(line, own):
                return True
            if _COMPANY_RE.search(to_simplified(line)) or self._cux_partner_in_text(line, own):
                return False
        return False

    def _cux_document_partner(self, role, parties, titles):
        own = self._cux_own_names()
        texts = [t for t in parties.get(role, []) if not self._cux_is_own(t, own)]
        result = {"text": texts[0] if texts else "", "partner_id": False, "display_name": "",
                  "match": "none", "candidates": []}
        for text in texts:
            found = self._cux_find_partner(text, own)
            if found["partner_id"]:
                return found
            if found["candidates"] and not result["candidates"]:
                result = found
        # no label: a known partner named in the lines above the table ("XX有限
        # 公司 报价单", the address block of a quotation)
        for line in titles[:15]:
            if self._cux_is_own(line, own):
                continue
            partner = self._cux_partner_in_text(line, own) or self._cux_partner_in_text(to_simplified(line), own)
            if partner:
                return self._cux_partner_result(line, partner, "title")
        if result["text"] or result["candidates"]:
            return result
        # an unknown company named there: proposed, to be searched or created
        for line in titles[:15]:
            if len(line) > 80 or self._cux_is_own(line, own) or not _COMPANY_RE.search(to_simplified(line)):
                continue
            if _DOC_TITLE_RE.match(to_simplified(line)):
                continue
            found = self._cux_find_partner(line, own)
            return found if found["partner_id"] or found["candidates"] else self._cux_partner_result(line, None, "none")
        return result

    def _cux_names_partner(self, text, partner, own):
        """Whether a text written for the other party names the partner of
        the document (or our own company, which is never a note)."""
        if self._cux_is_own(text, own) or name_key(text) == name_key(partner["text"]):
            return True
        if not partner["partner_id"]:
            return False
        return self._cux_find_partner(text, own)["partner_id"] == partner["partner_id"]

    def _cux_partner_details(self, items, partner_text, own):
        """``(details, used notes)``: the address, phone, e-mail and tax ID
        written with the other party, below its name (the address block of a
        letterhead) or as labels ("电话：", "Tax ID:") right after it.

        ``details`` has the keys of a partner (``street``, ``street2``,
        ``zip``, ``country_id``, ``phone``, ``email``, ``vat``) plus
        ``country`` (its name) and ``lines`` (the lines read).
        """
        key = name_key(partner_text)
        if not key:
            return {}, set()
        anchor, column = None, None
        # "客户：XX" first: the same name in the letterhead above is followed
        # by the title of the document, not by the details
        for pos, item in enumerate(items):
            if item["kind"] == "pair" and item["role"] in ("customer", "vendor") and name_key(item["value"]) == key:
                anchor = pos
                break
        for pos, item in enumerate(items if anchor is None else []):
            if item["kind"] == "free":
                for index, part in enumerate(item["parts"]):
                    if name_key(part) == key or (len(key) >= 6 and key in name_key(part)):
                        anchor, column = pos, (index, len(item["parts"]))
                        break
                if anchor is not None:
                    break
        if anchor is None:
            return {}, set()
        lines, labelled, used = [], {}, set()
        last_row = items[anchor]["row"]
        for item in items[anchor + 1:]:
            if item["row"] - last_row > 2 or len(lines) >= 4:
                break
            if item["kind"] == "pair":
                if item["role"] in ("customer", "vendor"):
                    break
                if item["role"] in DETAIL_ROLES and item["role"] not in labelled:
                    labelled[item["role"]] = item["value"]
                    used.add((item["label"], item["value"]))
                last_row = item["row"]
                continue
            parts = item["parts"]
            if column and len(parts) == column[1]:
                text = parts[column[0]]
            elif len(parts) == 1:
                text = parts[0]
            else:
                break
            simple = to_simplified(text)
            if (len(text) > 120 or self._cux_is_own(text, own) or _DOC_TITLE_RE.match(simple)
                    or _COMPANY_RE.search(simple) or _NOISE_LINE_RE.match(simple)
                    or LABEL_ROLES.get(label_key(text.rstrip(":： ")))):
                break
            if not _ADDRESS_HINT_RE.search(simple) and not self._cux_country(simple):
                break  # "采购订单", "QUOTATION": the title of the document
            lines.append(text)
            last_row = item["row"]
        details = {}
        address = []
        for text in lines + ([labelled["address"]] if "address" in labelled else []):
            email = _EMAIL_RE.search(text)
            if email:
                details.setdefault("email", email.group(0))
                text = text.replace(email.group(0), " ")
            phone = _PHONE_RE.search(text)
            if phone:
                details.setdefault("phone", phone.group(1).strip())
                text = text[:phone.start()] + " " + text[phone.end():]
            text = text.strip(" ,，;；|")
            if _PHONE_ONLY_RE.match(text):
                details.setdefault("phone", text)
                continue
            parts = [part.strip() for part in re.split(r"[,，]", text) if part.strip()]
            kept = []
            for part in parts:
                country = self._cux_country(part)
                if country and "country_id" not in details:
                    details["country_id"], details["country"] = country.id, country.display_name
                elif _ZIP_RE.match(part) and "zip" not in details:
                    details["zip"] = part
                else:
                    kept.append(part)
            if kept:
                address.append(", ".join(kept))
        for role in ("phone", "email", "vat"):
            if role in labelled:
                details[role] = labelled[role]
        if address:
            details["street"] = address[0]
            if len(address) > 1:
                details["street2"] = ", ".join(address[1:])
        if details:
            details["lines"] = lines + [labelled[role] for role in DETAIL_ROLES if role in labelled]
        return details, used

    def _cux_country(self, text):
        """The country a text names ("China", "中国", "USA"), in any installed language or English."""
        cache_key = ("cux_smart_import_countries", tuple(name_languages(self.env)))
        names = self.env.cr.cache.get(cache_key)
        if names is None:
            names = {}
            Country = self.env["res.country"].sudo()
            countries = Country.search([])
            for code in name_languages(self.env):
                for country in countries.with_context(lang=code):
                    names.setdefault(name_key(to_simplified(country.name)), country.id)
            codes = {country.code: country.id for country in countries}
            for alias, code in COUNTRY_ALIASES.items():
                if code in codes:
                    names.setdefault(name_key(alias), codes[code])
            self.env.cr.cache[cache_key] = names
        key = name_key(to_simplified(text or ""))
        country_id = names.get(key) if len(key) >= 2 else None
        return self.env["res.country"].browse(country_id) if country_id else None

    def _cux_partner_result(self, text, partner, match, candidates=None):
        return {
            "text": text,
            "partner_id": partner.id if partner else False,
            "display_name": partner.display_name if partner else "",
            "match": match,
            "candidates": candidates or [],
        }

    def _cux_find_partner(self, text, own=None):
        """The partner a text names. The name is compared as written and in
        Simplified Chinese: a customer of Taiwan may be recorded either way."""
        own = self._cux_own_names() if own is None else own
        texts = list(dict.fromkeys([text, to_simplified(text)]))
        candidates = []
        for variant in texts:
            found = self._cux_find_partner_text(variant, own)
            if found["partner_id"]:
                return dict(found, text=text)
            candidates = candidates or found["candidates"]
        return self._cux_partner_result(text, None, "none", candidates)

    def _cux_find_partner_text(self, text, own):
        Partner = self.env["res.partner"]
        alias = self.env["cux.paste.alias"]._cux_lookup("res.partner", text, None)
        if alias:
            return self._cux_partner_result(text, alias, "alias")
        key = name_key(text)
        if key and key not in own:
            self.env.cr.execute(
                f"SELECT id FROM res_partner WHERE active AND "
                f"regexp_replace(lower(name), %s, '', 'g') = %s ORDER BY parent_id NULLS FIRST, id LIMIT 5",
                [_NAME_PUNCT_RE, key],
            )
            ids = [row[0] for row in self.env.cr.fetchall()]
            partners = Partner.browse(ids).exists().filtered(lambda p: p.has_access("read"))
            commercial = partners.filtered(lambda p: not p.parent_id) or partners
            if len(commercial) == 1:
                return self._cux_partner_result(text, commercial, "exact")
        found = Partner.name_search(text, limit=6)
        found = [(pid, name) for pid, name in found if name_key(name) not in own]
        if len(found) == 1:
            return self._cux_partner_result(text, Partner.browse(found[0][0]), "fuzzy")
        partner = self._cux_partner_in_text(text, own)
        if partner:
            return self._cux_partner_result(text, partner, "fuzzy")
        return self._cux_partner_result(text, None, "none", [list(pair) for pair in found])

    def _cux_partner_in_text(self, text, own):
        """The partner whose whole name appears in a text (the longest)."""
        key = name_key(text)
        if len(key) < 4:
            return None
        self.env.cr.execute(
            f"SELECT id, name FROM res_partner WHERE active AND length(name) >= 4 AND "
            f"position(regexp_replace(lower(name), %s, '', 'g') in %s) > 0 "
            f"ORDER BY length(name) DESC, parent_id NULLS FIRST LIMIT 10",
            [_NAME_PUNCT_RE, key],
        )
        for pid, name in self.env.cr.fetchall():
            if name_key(name) in own:
                continue
            partner = self.env["res.partner"].browse(pid)
            if any(not user.share for user in partner.sudo().user_ids):
                continue  # one of our users ("Contact: Mitchell Admin"), not the other party
            if partner.has_access("read"):
                return partner.commercial_partner_id
        return None

    PARTNER_DETAIL_FIELDS = ("street", "street2", "zip", "city", "country_id", "phone", "email", "vat")

    def _cux_new_partner(self, doc, values):
        """Create the customer or vendor named in the file, with the details
        read with it (address, phone, e-mail, tax ID) as edited in the dialog.

        :return: ``(partner, error of the tax ID or None)``"""
        values = values or {}
        name = (values.get("name") or "").strip()
        if not name:
            raise UserError(self.env._("There is no name to create."))
        # without the defaults of the action of the orders
        Partner = self.env["res.partner"].with_context(clean_context(self.env.context))
        vals = {"name": name[:200]}
        for fname in self.PARTNER_DETAIL_FIELDS:
            value = values.get(fname)
            if fname not in Partner._fields or value in (None, False, ""):
                continue
            if fname == "country_id":
                country = self.env["res.country"].browse(int(value)).exists() if str(value).isdigit() else None
                if country:
                    vals[fname] = country.id
            else:
                vals[fname] = str(value).strip()[:200]
        if not Partner._fields["is_company"].compute:
            vals["is_company"] = True  # computed from the tax ID since Odoo 19
        rank = "customer_rank" if doc.get("partner_role", "customer") == "customer" else "supplier_rank"
        if rank in Partner._fields:
            vals[rank] = 1
        try:
            with mute_logger("odoo.sql_db"), self.env.cr.savepoint():
                return Partner.create(vals), None
        except (UserError, ValidationError) as e:
            # a tax ID that does not pass the checks of the country: the
            # partner is created without it, the user completes it later
            if "vat" not in vals:
                raise
            vals.pop("vat")
            return Partner.create(vals), error_message(e)

    @api.model
    def create_partner(self, model, name, details=None):
        """Create the company named in the file as the customer or the vendor
        of the document, with the details read with it.

        :return: ``{"id", "display_name"}``
        """
        doc = self._cux_handler(model).get("document")
        if not doc:
            raise UserError(self.env._("%s is not a document.", model))
        partner, _vat_error = self._cux_new_partner(doc, dict(details or {}, name=name))
        return {"id": partner.id, "display_name": partner.display_name}

    # ------------------------------------------------------------------
    # Creating the document
    # ------------------------------------------------------------------

    @api.model
    def import_document(self, job_id, sheet_index, header_row, header, rows, options=None):
        """Create the document and its lines.

        :param header: ``{"partner_id", "partner_text", "values": {role: text},
            "note", "total"}`` as edited in the dialog; ``new_partner``
            (``{"name", "street", "zip", "country_id", "phone", "email",
            "vat"...}``) instead of ``partner_id`` creates the partner with
            the document, and the undo of the import deletes it
        :param rows: ``[{"row", "values"}]``, the lines in write format
        :return: ``{"order_id", "order_name", "lines", "errors", "warnings",
            "amount_untaxed", "amount_total", "file_total"}``
        """
        options = options or {}
        job = self._cux_job_for_import(job_id)
        if job.state == "done":
            raise UserError(self.env._("This file was already imported: upload it again to import it again."))
        model = job.res_model
        handler = self._cux_handler(model)
        doc = handler.get("document")
        if not doc:
            raise UserError(self.env._("%s is not a document.", model))
        Order, Line = self.env[model], self.env[doc["line_model"]]
        partner = self.env["res.partner"].browse(int(header.get("partner_id") or 0)).exists()
        new_partner = None
        warnings = []
        if not partner and (header.get("new_partner") or {}).get("name"):
            partner, vat_error = self._cux_new_partner(doc, header["new_partner"])
            new_partner = partner
            if vat_error:
                warnings.append(self.env._(
                    "%(partner)s was created without its tax ID: %(error)s",
                    partner=partner.display_name, error=vat_error,
                ))
        if not partner:
            raise UserError(self.env._("Choose the %s first.", self._cux_document_info(model, handler)["partner_label"]))
        if header.get("partner_text") and (header.get("remember_partner") or new_partner):
            # the next file naming it so finds it
            self.env["cux.paste.alias"]._cux_remember("res.partner", header["partner_text"], partner.id, None)

        vals = {"partner_id": partner.id}
        later = {}
        # key fields: {role: value} as edited in the dialog (dates, texts,
        # record ids); "values" is the older form, texts only
        given = dict(header.get("values") or {})
        given.update(header.get("fields") or {})
        for role, fname in self._cux_document_fields(model, doc).items():
            raw = given.get(role)
            if raw in (None, False, ""):
                continue
            field = Order._fields[fname]
            if field.type == "many2one":
                record = self.env[field.comodel_name].browse(int(raw)).exists() if str(raw).isdigit() else None
                value = record.id if record else None
            else:
                value = self._cux_header_value(field, str(raw))
            if value is None:
                continue
            if role in doc.get("after_lines", ()):
                later[fname] = value
            else:
                vals[fname] = value
        for fname, value in (header.get("field_extras") or {}).items():
            if fname == "incoterm_location" and fname in Order._fields and value:
                vals[fname] = value
        allowed = {cand["name"] for cand in self._cux_header_fields(model, doc).values()}
        for item in header.get("extra") or []:
            if item.get("name") in allowed and item.get("value") is not None:
                vals.setdefault(item["name"], item["value"])
        self._cux_document_defaults(model, doc, vals, partner)
        # the lines are computed as in the form of a new order (prices,
        # taxes and descriptions from the onchanges), then created with the
        # order in one go: no tracking message per line in the chatter
        errors = []
        relation = doc["relation_field"]
        line_field = doc.get("line_field", "order_line")
        fnames = sorted({f for item in rows for f in (item.get("values") or {}) if f in Line._fields})
        spec = {fname: {} for fname in fnames}
        Paste = self._cux_paste()
        defaults = Paste._cux_defaults(Line, {relation: dict(vals)}, spec, keep={relation})
        prepared = []  # (row, vals)
        for item in rows:
            line = Paste._cux_replay(Line, defaults, dict(item.get("values") or {}), spec, keep={relation})
            for warning in line.get("warnings") or []:
                if warning not in warnings:
                    warnings.append(warning)
            if line.get("error"):
                errors.append({"row": item["row"], "message": line["error"]})
                continue
            line_vals = Paste._cux_create_vals(Line, line["write"])
            line_vals.pop(relation, None)
            prepared.append((item["row"], line_vals))
        order, count = None, 0
        try:
            with mute_logger("odoo.sql_db"), self.env.cr.savepoint():
                order = Order.create(dict(vals, **{line_field: [Command.create(v) for _row, v in prepared]}))
                self.env.flush_all()
            count = len(prepared)
        except (UserError, ValidationError, AccessError, ValueError, psycopg2.Error):
            # find out which lines fail, and create the others
            order = Order.create(vals)
            for row, line_vals in prepared:
                try:
                    with mute_logger("odoo.sql_db"), self.env.cr.savepoint():
                        Line.create(dict(line_vals, **{relation: order.id}))
                        self.env.flush_all()
                    count += 1
                except (UserError, ValidationError, AccessError, ValueError, psycopg2.Error) as e:
                    errors.append({"row": row, "message": error_message(e)})
        if later:
            order.write(later)
        self._cux_post_source(order, job, header.get("note"))

        price_title = header.get("price_title") or ""
        lines = order[line_field]
        if count and "tax_ids" in Line._fields and _TAX_INCLUDED_RE.search(price_title) and any(
            not tax.price_include for tax in lines.tax_ids
        ):
            warnings.insert(0, self.env._(
                "The prices of the file include taxes (“%s”), but the taxes of the lines are added to "
                "the prices: check the prices or the taxes before confirming.", price_title,
            ))
        # the amounts of the document: before and with taxes for an order, the
        # sum of the lines for a document without taxes (an opportunity)
        amount_fields = [f for f in doc.get("amount_fields", ("amount_untaxed", "amount_total")) if f in Order._fields]
        amounts = [order[f] for f in amount_fields]
        currency_field = doc.get("currency_field", "currency_id")
        currency = order[currency_field] if currency_field in Order._fields else self.env.company.currency_id
        file_total = header.get("total")
        if file_total not in (None, False, "") and count and amounts:
            file_total = float(file_total)
            matches = any(
                float_compare(file_total, amount, precision_rounding=max(currency.rounding, 0.01) * 2) == 0
                for amount in amounts
            )
            if not matches and len(amounts) > 1:
                warnings.insert(0, self.env._(
                    "The total of the file is %(file)s, the order comes to %(untaxed)s before taxes and "
                    "%(total)s with taxes: check the prices, quantities and taxes.",
                    file=f"{file_total:,.2f}", untaxed=f"{amounts[0]:,.2f}", total=f"{amounts[-1]:,.2f}",
                ))
            elif not matches:
                warnings.insert(0, self.env._(
                    "The total of the file is %(file)s, the lines come to %(amount)s: check the prices and "
                    "quantities.", file=f"{file_total:,.2f}", amount=f"{amounts[0]:,.2f}",
                ))
        errors.sort(key=lambda error: error["row"])
        job.write({
            "state": "done",
            "sheet_name": options.get("sheet_name") or False,
            "header_row": header_row + 1 if header_row is not None and header_row >= 0 else 0,
            "mode": "create",
            "created_ids": [order.id],
            "created_count": 1,
            "error_count": len(errors),
            "created_partner_id": new_partner.id if new_partner else False,
        })
        job._cux_add_log([
            self.env._("%(order)s: %(count)s lines", order=order.display_name, count=count),
        ] + ([
            self.env._("%s was created.", new_partner.display_name),
        ] if new_partner else []) + [
            self.env._("Row %(row)s: %(message)s", row=error["row"] + 1, message=error["message"])
            for error in errors
        ] + warnings)
        return {
            "order_id": order.id,
            "order_name": order.display_name,
            "lines": count,
            "errors": errors,
            "warnings": warnings,
            "amount_untaxed": amounts[0] if amounts else 0.0,
            "amount_total": amounts[-1] if amounts else 0.0,
            "file_total": file_total if file_total not in ("", None) else False,
            "partner_created": new_partner.display_name if new_partner else False,
        }

    def _cux_document_defaults(self, model, doc, vals, partner):
        """Hook: the values of a new document the file does not give.

        By default the ``"defaults"`` of the handler (``{"type":
        "opportunity"}``), unless the action of the list gives its own
        (``default_type`` of the context)."""
        for fname, value in (doc.get("defaults") or {}).items():
            if f"default_{fname}" not in self.env.context:
                vals.setdefault(fname, value)

    def _cux_post_source(self, order, job, note):
        """Keep the file and its notes on the document, as an internal note
        (the "note" field of an order is printed: terms and conditions)."""
        if not hasattr(order, "message_post"):
            return
        attachments = []
        if job.attachment_id:
            attachments = job.attachment_id.copy({"res_model": order._name, "res_id": order.id}).ids
        body = plaintext2html(self.env._("Imported from %s.", job.name))
        if note:
            # Markup + Markup stays Markup: a str would be escaped by message_post
            body += plaintext2html(note)
        order.message_post(body=body, attachment_ids=attachments, message_type="comment",
                           subtype_xmlid="mail.mt_note")

    def _cux_header_value(self, field, text):
        text = (text or "").strip()
        if not text:
            return None
        if field.type in ("char", "text"):
            return text
        if field.type == "html":
            return plaintext2html(text)
        iso = self._cux_date_text(text)
        if not iso:
            return None
        day = fields.Date.to_date(iso)
        if field.type == "date":
            return fields.Date.to_string(day)
        if field.type == "datetime":
            tz = pytz.timezone(self.env.context.get("tz") or self.env.user.tz or "UTC")
            moment = tz.localize(fields.Datetime.to_datetime(f"{day.isoformat()} 08:00:00"))
            return fields.Datetime.to_string(moment.astimezone(pytz.UTC).replace(tzinfo=None))
        return None
