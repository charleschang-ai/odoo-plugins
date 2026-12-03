from odoo import api, models

# (field, listed first in the column drop-downs); fields of modules that are
# not installed (taxes without accounting, ...) are left out by the engine
PRODUCT_FIELDS = [
    ("name", True),
    ("default_code", True),
    ("barcode", True),
    ("list_price", True),
    ("standard_price", True),
    ("categ_id", True),
    ("uom_id", True),
    ("type", True),
    ("is_storable", True),
    ("description_sale", True),
    ("sale_ok", False),
    ("purchase_ok", False),
    ("taxes_id", False),
    ("supplier_taxes_id", False),
    ("description_purchase", False),
    ("description", False),
    ("weight", False),
    ("volume", False),
    ("product_tag_ids", False),
]
KEY_FIELDS = ["default_code", "barcode", "name"]

# Column titles of product lists, compared without case, spaces, punctuation
# and units in brackets ("单价(元)" is "单价").
SYNONYMS = {
    "name": """产品名称 商品名称 品名 名称 物料名称 存货名称 货品名称 产品 商品 productname itemname name
        product producttitle title goodsname commodity""",
    "default_code": """产品编码 商品编码 物料编码 编码 货号 料号 品号 商品编号 产品编号 存货编码 物料号 物料代码
        产品代码 内部参考 itemno itemnumber itemcode item sku partno partnumber code productcode reference
        internalreference ref part material materialno materialcode modelno modelnumber catalogno
        catno productno productnumber productid stockcode articleno article""",
    "barcode": "条码 条形码 国际条码 商品条码 barcode ean ean13 ean8 upc upca gtin jan",
    "list_price": """售价 销售价 销售单价 零售价 单价 价格 销售价格 标准售价 报价 unitprice price salesprice
        saleprice listprice retailprice sellingprice msrp rrp srp retail priceeach""",
    # a vendor's selling price is our cost: 出厂价, 供货价 of a vendor price list
    "standard_price": """成本 成本价 进价 采购价 采购单价 进货价 出厂价 供货价 结算价 拿货价 cost costprice
        purchaseprice unitcost factoryprice exworksprice supplierprice""",
    "uom_id": "单位 计量单位 uom unit unitofmeasure um unitofmeasurement",
    "categ_id": "类别 分类 产品类别 产品分类 商品类别 商品分类 category productcategory categories productgroup group",
    "sale_ok": "可销售 是否可销售 canbesold sellable salesok sale",
    "purchase_ok": "可采购 是否可采购 canbepurchased purchasable purchaseok",
    "description_sale": "销售描述 salesdescription",
    "weight": "重量 毛重 净重 weight grossweight netweight weightkg",
    "volume": "体积 volume",
    "product_tag_ids": "标签 tags tag",
    "type": "产品类型 类型 producttype type",
}


class CuxSmartImportEngine(models.AbstractModel):
    _inherit = "cux.smart.import.engine"

    @api.model
    def _cux_handlers(self):
        handlers = super()._cux_handlers()
        handler = {
            "candidates": [{"name": fname, "visible": visible} for fname, visible in PRODUCT_FIELDS],
            "key_fields": KEY_FIELDS,
            "image_field": "image_1920",
            "synonyms": {fname: words.split() for fname, words in SYNONYMS.items()},
            "name_field": "name",
            "code_field": "default_code",
            # a "Description" column is the name when there is no name column
            "name_fallback": ["description_sale", "description"],
        }
        handlers["product.template"] = handler
        handlers["product.product"] = dict(handler)
        return handlers
