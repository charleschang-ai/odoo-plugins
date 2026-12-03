from odoo import api, models

LINE_FIELDS = [
    ("product_id", True),
    ("name", True),
    ("product_qty", True),
    ("uom_id", True),
    ("price_unit", True),
    ("discount", True),
    ("date_planned", True),
    ("tax_ids", False),
]

# Column titles of the lines of a quotation, compared without case, spaces,
# punctuation and units in brackets.
LINE_SYNONYMS = {
    "product_id": """物料编码 产品编码 商品编码 编码 货号 料号 品号 物料号 物料代码 产品代码 存货编码 商品编号
        产品编号 item itemno itemnumber itemcode partno partnumber sku code productcode article articleno
        part material materialno materialnumber materialcode modelno modelnumber catalogno catalognumber
        catno productno productnumber productid itemid stockcode stockno 品项编号 商品代码""",
    "name": """品名 名称 产品名称 商品名称 物料名称 货品名称 描述 产品描述 品名规格 description productname
        itemdescription productdescription goodsdescription descriptionofgoods itemname commodity
        details particulars 品名及规格 品名规格型号 货品描述 商品描述""",
    "product_qty": "qtyordered orderedquantity quantityordered ordered pcs 订量 下单数量 订单数量 采购数量 报价数量 qty quantity orderqty",
    "uom_id": "单位 计量单位 uom unit unitofmeasure um unitofmeasurement measure 单位名称",
    "price_unit": """单价 含税单价 未税单价 不含税单价 价格 报价 unitprice price netprice priceeach
        priceperunit unitcost unitrate rate uprice salesprice sellingprice purchaseprice 单价元 成交价""",
    "discount": "折扣 折扣率 discount disc discountrate discountpercent discpercent 折让 优惠",
    "date_planned": "交货日期 到货日期 需求日期 要求到货日期 deliverydate requireddate",
}


class CuxSmartImportEngine(models.AbstractModel):
    _inherit = "cux.smart.import.engine"

    @api.model
    def _cux_handlers(self):
        handlers = super()._cux_handlers()
        handlers["purchase.order"] = {
            "candidates": [{"name": fname, "visible": visible} for fname, visible in LINE_FIELDS],
            "synonyms": {fname: words.split() for fname, words in LINE_SYNONYMS.items()},
            "product_field": "product_id",
            "line_name_field": "name",
            "document": {
                "line_model": "purchase.order.line",
                "relation_field": "order_id",
                "partner_role": "vendor",
                "fields": {"ref": "partner_ref", "delivery": "date_planned", "deadline": "date_order"},
                # date_order of a purchase order is its deadline, not the date
                # of the vendor's quotation: that date stays in the notes. The
                # date until which the vendor's quotation is valid is the
                # deadline to order.
                "exclude_roles": ("date",),
                "role_aliases": {"validity": "deadline"},
                # the expected date of an order is set on its lines
                "after_lines": ("delivery",),
            },
        }
        return handlers
