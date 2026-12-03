"""Words used to recognize pasted columns and values.

Every word is compared after ``paste_parsers.norm_header()``: lower case, no
spaces or punctuation, full-width characters, accents, Traditional Chinese and
Japanese kanji folded. "Unit Price", "unit_price" and "UNIT-PRICE" are all
"unitprice"; "數量", "数量" and Japanese "数量" are the same word; "單價" and
"単価" are "单价". The words below can thus be written in any of these forms
(multi-word English titles are written with "_").
"""

from .paste_parsers import norm_header

# Header words for a kind of field ("role"). A field's own label, in every
# installed language, is always recognized on top of these.
ROLE_WORDS = {
    "product": """
        product products item items sku part partno partnumber article material goods itemcode
        itemno itemnumber productcode productno model 产品 商品 品名 物料 料号 物料编码 物料编号
        物料号 产品编码 产品编号 商品编码 商品编号 货号 型号 产品型号 品号 存货 存货编码 存货名称
        物料名称 产品名称 商品名称 名称 品名规格 零件号 件号 配件 货品 货品名称 品项
    """,
    "name": """
        name 名称 品名 产品名称 商品名称 物料名称 客户名称 公司名称 供应商名称 姓名 联系人姓名
        全称 简称
    """,
    "qty": """
        qty qtys quantity quantities pcs count ordered orderqty 数量 订购数量 订单数量 采购数量
        销售数量 件数 数目 订货量 订货数量 需求数量 发货数量 开票数量 个数 台数 套数 支数 只数 箱数
        下单数量 需求量 采购量 销售量
    """,
    "uom": """
        uom unit units unitofmeasure measure 单位 计量单位 基本单位 销售单位 采购单位 包装单位
    """,
    "price": """
        price unitprice up rate salesprice saleprice sellingprice listprice 单价 价格 含税单价 不含税单价
        未税单价 含税价 未税价 售价 销售价 销售单价 销售价格 报价 零售价 标价 牌价
    """,
    "cost": """
        cost costprice standardprice purchaseprice 成本 成本价 成本单价 标准成本 进价 采购价 采购单价
        进货价 采购价格
    """,
    "discount": "discount disc discountrate 折扣 折扣率 优惠 折让 折扣百分比",
    "description": """
        description desc label note notes remark remarks comment comments spec specs specification
        描述 说明 备注 规格 规格型号 型号规格 摘要 明细 内容 项目 要求 附注 备注说明 产品描述
        标签 凭证摘要 摘要说明 费用说明 事由 用途
    """,
    "date": """
        date deliverydate duedate expecteddate scheduleddate orderdate 日期 交期 交货日期 到货日期
        需求日期 计划日期 发货日期 下单日期 订单日期 预计日期 预计到货 要求交期 到期日 到期日期
        记账日期 凭证日期 开票日期 业务日期 发票日期
    """,
    "tax": "tax taxes vat taxrate 税 税率 税种 税项 销项税 进项税 增值税 税码",
    "code": """
        code reference internalreference ref sku itemcode productcode partno partnumber 编码 编号
        内部参考 内部编码 内部参考号 产品编码 产品编号 商品编码 商品编号 物料编码 物料编号 货品编号
        料号 货号 品号 型号 代码
    """,
    "barcode": "barcode ean ean13 upc gtin 条码 条形码 国际条码 商品条码",
    "category": """
        category productcategory categ 类别 分类 产品类别 产品分类 商品分类 大类 小类 类目
    """,
    "ptype": "type producttype 类型 产品类型 商品类型 种类",
    "account": """
        account accountcode accountname glaccount 科目 会计科目 收入科目 费用科目 科目编码 科目代码
        科目名称 总账科目 明细科目 科目编号
    """,
    "debit": "debit dr debitamount 借方 借方金额 借方发生额 借方本币 借",
    "credit": "credit cr creditamount 贷方 贷方金额 贷方发生额 贷方本币 贷",
    "currency": "currency cur 币种 货币 币别",
    "amount_currency": "amountcurrency foreignamount 外币金额 原币金额 原币",
    "partner": """
        customer vendor supplier partner contact 客户 供应商 联系人 往来单位 客商 业务伙伴 合作伙伴
        辅助核算 对方单位
    """,
    "ref": """
        ref reference code no number 编号 编码 代码 客户编号 客户编码 客户代码 供应商编号 供应商编码
        供应商代码 档案编号 参考
    """,
    "job": "jobposition jobtitle position 职位 职务 岗位 头衔",
    "email": "email mail emailaddress 邮箱 电子邮件 邮件 电邮",
    "phone": "phone tel telephone mobile cell 电话 手机 联系电话 手机号 座机 联系方式",
    "vat": "vat taxid 税号 纳税人识别号 统一社会信用代码 信用代码",
    "street": "street address 地址 街道 详细地址 联系地址 通讯地址",
    "city": "city 城市 市",
    "zip": "zip postcode postalcode 邮编 邮政编码",
    "state": "state province 省 省份 州",
    "country": "country 国家 国家地区",
    "website": "website url 网站 网址 主页",
    "weight": "weight 重量 毛重 净重 单重",
    "volume": "volume cbm 体积 立方",
    "lead": "leadtime deliverylead 交货期 提前期 交货天数 交货周期",
}

# Titles of customers' and vendors' documents in other languages and in the
# wording of Taiwan, Hong Kong and Japan.
OTHER_LANGUAGE_WORDS = {
    "product": """
        item_no item_# item_code part_no part_# part_number product_no product_code material_no
        article_no model_no catalog_no cat_no style_no sku_no goods_name commodity merchandise
        品項 品項名稱 貨品 貨品名稱 貨品編號 商品編號 料號 品號 零件編號
        品番 品名 商品名 商品コード 型番 部品番号 品目
        품명 품번 상품명 제품명 모델명
        artikel artikelnummer artikelnr produkt
        article reference produit
        articulo codigo_articulo producto referencia
        articolo prodotto codice_articolo
        produto mã_hàng tên_hàng sản_phẩm
    """,
    "qty": """
        qty_ordered ordered_qty order_qty quantity_ordered no_of_pcs pieces nos q'ty qtty
        訂購數量 數量
        数量 個数 注文数 発注数 入数
        수량 주문수량
        menge anzahl stuck
        quantite qte
        cantidad cant
        quantita quantidade số_lượng jumlah
    """,
    "uom": """
        u/m um unit_of_measure measure_unit
        單位 計量單位
        単位
        단위
        einheit me
        unite
        unidad
        unita unidade đơn_vị satuan
    """,
    "price": """
        unit_price price_each each net_price selling_price sales_price u/p
        單價 售價 含稅單價 未稅單價 報價
        単価 価格 販売価格 売価 税抜単価 税込単価
        단가 판매가
        einzelpreis preis stuckpreis
        prix_unitaire prix pu
        precio_unitario precio
        prezzo_unitario prezzo preco_unitario đơn_giá harga_satuan
    """,
    "cost": """
        unit_cost cost_price purchase_price buying_price
        成本 進價 採購價 採購單價
        原価 仕入価格 仕入単価
        원가 매입가
        einkaufspreis prix_d'achat precio_de_compra
    """,
    "discount": """
        disc% discount% discount_rate
        折扣 折讓
        値引 割引 値引率 割引率
        할인 할인율
        rabatt remise descuento sconto desconto chiết_khấu diskon
    """,
    "description": """
        item_description product_description goods_description description_of_goods particulars
        details remarks memo specification
        規格 說明 備註 摘要 描述
        摘要 備考 仕様 規格 説明 内容
        비고 규격 사양 설명
        beschreibung bemerkung bezeichnung
        libelle remarque designation
        descripcion observaciones
        descrizione note descricao mô_tả ghi_chú keterangan
    """,
    "date": """
        delivery_date due_date ship_date shipping_date eta etd required_date req_date need_date
        交貨日期 交期 出貨日期 到貨日期 需求日期
        納期 納品日 出荷日 日付 希望納期
        납기 납기일 일자
        liefertermin lieferdatum datum
        date_de_livraison delai
        fecha_de_entrega fecha
        data_consegna data_de_entrega ngày_giao tanggal
    """,
    "tax": """
        tax_rate vat_rate gst tax_code
        稅率 營業稅 稅別
        税率 消費税 税区分
        세율 부가세
        steuersatz mwst ust tva iva taxe imposta thuế pajak ppn
    """,
    "code": """
        item_code product_code part_no part_number sku internal_reference
        編號 料號 貨號 品號 產品編號
        品番 コード 商品コード
        품번 코드
        artikelnummer reference codigo codice ma
    """,
    "barcode": "barcode ean jan jan_code upc 條碼 條形碼 バーコード 바코드 strichcode code_barre",
    "category": "category 類別 分類 カテゴリ 分類 분류 kategorie categorie categoria",
    "account": "account 會計科目 科目 勘定科目 계정과목 konto compte cuenta conto",
    "debit": "debit dr 借方 借方金額 借方 차변 soll debe dare",
    "credit": "credit cr 貸方 貸方金額 貸方 대변 haben haber avere",
    "partner": """
        customer vendor supplier customer_name supplier_name vendor_name
        客戶 供應商 廠商 往來單位
        取引先 得意先 仕入先 顧客
        거래처 고객 공급업체
        kunde lieferant client fournisseur cliente proveedor fornitore khách_hàng pelanggan
    """,
    "vat": "tax_id vat_no gst_no 統一編號 統編 稅號 法人番号 사업자등록번호 ust_id siret nif cif",
    "phone": "tel tel_no phone_no 電話 聯絡電話 電話番号 전화 전화번호 telefon telephone telefono",
    "email": "e-mail email_address 郵箱 電子郵件 メール 이메일 courriel correo",
    "street": "address 地址 住所 주소 adresse direccion indirizzo endereco địa_chỉ alamat",
    "weight": "weight net_weight gross_weight n.w. g.w. nw gw 重量 淨重 毛重 重量 중량 gewicht poids peso",
    "volume": "volume cbm 體積 材積 容積 부피",
}
for role, words in OTHER_LANGUAGE_WORDS.items():
    ROLE_WORDS[role] = ROLE_WORDS.get(role, "") + " " + words

# every word in the form headers are compared in
ROLE_WORDS = {
    role: {key for key in (norm_header(word) for word in words.split()) if key}
    for role, words in ROLE_WORDS.items()
}

# Header words that disqualify a partial match for a role: "总价格" or "金额"
# is the line total, not the unit price.
ROLE_EXCLUDED_WORDS = {
    "price": ("总", "金额", "合计", "小计", "amount", "total", "subtotal", "extended", "extprice",
              "betrag", "montant", "importe", "importo", "金额", "합계", "금액"),
    "cost": ("总", "金额", "合计", "amount", "total", "extended"),
    "discount": ("金额", "amount", "total"),
    "qty": ("金额", "amount", "price", "价"),
}
ROLE_EXCLUDED_WORDS = {
    role: tuple(norm_header(word) for word in words) for role, words in ROLE_EXCLUDED_WORDS.items()
}

# Field name patterns giving the role of a field (first match wins).
ROLE_BY_NAME = (
    ("product", r"^product(_variant|_template|_tmpl)?_id$"),
    ("qty", r"(^|_)(qty|quantity)(_|$)"),
    ("uom", r"(^|_)uom(_id)?$|^product_uom(_id)?$"),
    ("discount", r"discount"),
    ("price", r"^price_unit$|^price$|^list_price$|^lst_price$|(^|_)unit_price$"),
    ("cost", r"^standard_price$"),
    ("code", r"^default_code$"),
    ("ref", r"^ref$"),
    ("job", r"^function$"),
    ("barcode", r"^barcode$"),
    ("ptype", r"^type$"),
    ("tax", r"(^|_)tax(es)?(_ids?)?$"),
    ("category", r"^categ_id$|category"),
    ("account", r"^account_id$"),
    ("debit", r"^debit$"),
    ("credit", r"^credit$"),
    ("currency", r"^currency_id$"),
    ("amount_currency", r"^amount_currency$"),
    ("partner", r"^partner_id$"),
    ("description", r"^(description(_sale|_purchase)?|comment|note|notes)$"),
    ("email", r"email"),
    ("phone", r"^phone$|mobile"),
    ("vat", r"^vat$"),
    ("street", r"^street2?$"),
    ("city", r"^city$"),
    ("zip", r"^zip$"),
    ("state", r"^state_id$"),
    ("country", r"^country_id$"),
    ("website", r"^website$"),
    ("weight", r"weight"),
    ("volume", r"volume"),
    ("lead", r"lead"),
    ("date", r"date"),
)
ROLE_BY_COMODEL = {
    "product.product": "product",
    "product.template": "product",
    "uom.uom": "uom",
    "account.tax": "tax",
    "account.account": "account",
    "res.partner": "partner",
    "product.category": "category",
    "res.country": "country",
    "res.country.state": "state",
    "res.currency": "currency",
}

# Replay order when fields don't depend on each other: what a user would type
# first. Descriptions come last so that a product change does not overwrite them.
ROLE_RANK = {"product": 0, "uom": 1, "qty": 2, "price": 3, "cost": 3, "discount": 4, "tax": 5}
TYPE_RANK = {
    "many2one": 1, "selection": 6, "boolean": 6, "date": 6, "datetime": 6,
    "integer": 7, "float": 7, "monetary": 7, "many2many": 8,
    "char": 9, "text": 9, "html": 9,
}

# Usual names of units of measure, by external id of the unit.
UNIT_WORDS = {
    "uom.product_uom_unit": """
        个 件 只 台 套 支 张 把 块 条 根 本 部 双 对 枚 颗 粒 瓶 盒 包 袋 桶 卷 片 位 次
        pc pcs piece pieces ea each unit units u
    """,
    "uom.product_uom_dozen": "打 dozen dozens dz doz",
    "uom.product_uom_kgm": "公斤 千克 kg kgs kilo kilogram kilograms",
    "uom.product_uom_gram": "克 g gr gram grams",
    "uom.product_uom_ton": "吨 t ton tons tonne",
    "uom.product_uom_meter": "米 m meter meters metre",
    "uom.product_uom_cm": "厘米 cm centimeter",
    "uom.product_uom_millimeter": "毫米 mm millimeter",
    "uom.product_uom_km": "公里 千米 km kilometer",
    "uom.product_uom_litre": "升 公升 l lt liter litre liters",
    "uom.product_uom_milliliter": "毫升 ml milliliter",
    "uom.product_uom_hour": "小时 时 h hr hrs hour hours",
    "uom.product_uom_day": "天 日 d day days",
    "uom.product_uom_minute": "分钟 min mins minute minutes",
    "uom.product_uom_square_meter": "平方米 平米 平方 m2 m² sqm",
    "uom.product_uom_cubic_meter": "立方米 方 m3 m³ cbm",
}
UNIT_WORDS = {
    word.lower(): xmlid for xmlid, words in UNIT_WORDS.items() for word in words.split()
}

# The usual field of a kind, preferred when several fields have the same label
# ("Unit" is the unit of measure of the line, not the unit of its section).
CANONICAL_FIELDS = {
    "product": ("product_id",),
    "uom": ("product_uom_id", "uom_id", "product_uom"),
    "qty": ("product_uom_qty", "quantity", "product_qty"),
    "price": ("price_unit", "list_price"),
    "cost": ("standard_price",),
    "discount": ("discount",),
    "tax": ("tax_ids", "tax_id", "taxes_id"),
    "description": ("name",),
    "name": ("name",),
    "code": ("default_code",),
    "category": ("categ_id",),
    "account": ("account_id",),
    "debit": ("debit",),
    "credit": ("credit",),
    "partner": ("partner_id",),
    "street": ("street",),
    "phone": ("phone",),
}

# What a header means in the list of a given model: "客户" in the list of
# contacts is the name of the contact, "产品" in the list of products its name.
MODEL_WORDS = {
    "product.template": {
        "name": "产品 商品 物料 货品 品项 product item goods material",
        "description_sale": "销售描述 销售说明 销售备注 salesdescription",
        "description_purchase": "采购描述 采购说明 采购备注 purchasedescription",
    },
    "res.partner": {
        "name": """
            客户 供应商 公司 单位 单位名称 往来单位 联系人 customer vendor supplier company
            companyname customername vendorname suppliername contact contactname
        """,
        "street": "地址 详细地址 联系地址 通讯地址 公司地址 address",
        "comment": "备注 说明 notes note remark remarks",
    },
}
MODEL_WORDS["product.product"] = MODEL_WORDS["product.template"]
# a vendor's unit cost is the unit price of a purchase line or of a bill line
MODEL_WORDS["purchase.order.line"] = {
    "price_unit": "unit_cost cost_price purchase_price 进价 采购价 采购单价 进货价 仕入単価 仕入価格",
}
MODEL_WORDS = {
    model: {
        fname: {key for key in (norm_header(word) for word in words.split()) if key}
        for fname, words in fields.items()
    }
    for model, fields in MODEL_WORDS.items()
}

# Languages whose field labels are read from the translations shipped with
# the modules (i18n/<code>.po), whether the language is installed or not: a
# customer's document in Traditional Chinese, Japanese, German, ... names its
# columns with the labels of these translations.
FIELD_LABEL_LANGUAGES = (
    "zh_TW", "ja", "ko", "vi", "th", "id", "ms", "de", "fr", "es", "it", "pt", "pt_BR", "nl",
    "ru", "tr", "ar", "pl",
)

# Headers of row numbers: never mapped (not even to the "sequence" field).
IGNORED_HEADERS = {
    norm_header(word) for word in (
        "序号", "行号", "项次", "序", "項次", "No", "Nr", "No.", "num", "row_no", "line_no", "line", "S/N",
        "SN", "S.No", "Sr.No", "#", "番号", "行番号", "No.", "번호", "순번", "Pos", "Pos.",
        "Ligne", "Línea", "Riga", "STT",
    )
} - {""}

# Models whose records need more than a name (an account needs a code and a
# type, a tax a rate): a missing record is created from its form, never from
# the pasted text alone.
NO_QUICK_CREATE = {
    "account.account", "account.tax", "account.journal", "account.fiscal.position",
    "account.payment.term", "account.analytic.account", "account.incoterms",
    "res.users", "res.company", "res.currency", "res.country", "res.country.state", "res.lang",
    "res.groups", "res.bank", "res.partner.bank", "uom.uom", "product.pricelist",
    "stock.location", "stock.warehouse", "stock.picking.type", "stock.lot",
}

# Fields that never make sense as a pasted column.
EXCLUDED_FIELDS = {
    "id", "display_name", "create_uid", "create_date", "write_uid", "write_date",
    "message_follower_ids", "message_ids", "message_partner_ids", "activity_ids",
    "website_message_ids", "access_token", "access_url", "is_favorite",
}
EXCLUDED_PREFIXES = ("message_", "activity_", "website_message", "rating_", "access_", "has_message")
