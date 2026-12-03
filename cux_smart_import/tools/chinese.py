"""Traditional to Simplified Chinese, for matching only.

Files from Taiwan, Hong Kong and Macau are written in Traditional Chinese
("訂單號", "數量", "單價", "客戶"). Column titles, labels, units and names
are compared after converting them to Simplified Chinese; the texts kept on
the records are not changed.

The table covers the characters of business documents (orders, quotations,
units, products, companies, addresses), character by character: no library
is needed. Characters with several Simplified forms depending on the word
(乾, 著, 髮...) are left out.
"""

import re

# pairs "traditional simplified", separated by spaces
_PAIRS = """
訂订 單单 號号 數数 價价 額额 總总 計计 編编 碼码 產产 規规 範范 貨货 戶户 應应 備备 註注 稅税 條条
圖图 類类 別别 報报 採采 購购 銷销 項项 稱称 說说 據据 幣币 匯汇 運运 費费 發发 聯联 絡络 電电 話话
傳传 郵邮 區区 縣县 鄉乡 鎮镇 達达 間间 時时 實实 際际 準准 標标 圍围 樣样 寬宽 長长 淨净 體体 積积
紙纸 裝装 個个 隻只 臺台 張张 塊块 雙双 對对 組组 捲卷 顆颗 頁页 冊册 盤盘 噸吨 兩两 釐厘 寶宝 業业
務务 員员 經经 負负 責责 簽签 約约 買买 賣卖 進进 庫库 倉仓 儲储 輸输 種种 屬属 選选 擇择 優优 讓让
開开 給给 於于 與与 為为 這这 們们 來来 從从 後后 裡里 裏里 麼么 會会 現现 東东 車车 門门 問问 題题
學学 習习 識识 機机 鐵铁 鋼钢 鋁铝 銅铜 錫锡 鋅锌 鍍镀 絲丝 釘钉 墊垫 軸轴 齒齿 輪轮 閥阀 錶表 線线
纜缆 燈灯 關关 筆笔 記记 書书 膠胶 帶带 壺壶 鉗钳 錘锤 鑽钻 適适 換换 頭头 確确 認认 狀状 態态 處处
濟济 預预 餘余 層层 欄栏 檔档 資资 訊讯 網网 錢钱 帳账 賬账 銀银 結结 擬拟 證证 憑凭 細细 節节 寫写
讀读 檢检 測测 試试 驗验 簡简 漢汉 語语 廠厂 製制 國国 須须 鬆松 緊紧 構构 級级 側侧 動动 靜静 鍵键
顯显 專专 營营 團团 貿贸 華华 豐丰 興兴 龍龙 灣湾 廣广 馬马 陳陈 劉刘 楊杨 黃黄 趙赵 吳吴 鄭郑 謝谢
許许 葉叶 蘇苏 盧卢 蔣蒋 顏颜 藍蓝 紅红 綠绿 週周 鐘钟 請请 貴贵 遞递 島岛 徑径 圓圆 壓压 溫温 濕湿
氣气 螢萤 腦脑 憶忆 蓋盖 擔担 籤签 貼贴 環环 護护 質质 鍋锅 盞盏 飾饰 設设 億亿 萬万 樓楼 棟栋 廳厅
辦办 復复 複复 併并 並并 僅仅 佈布 幾几 無无 謂谓 載载 綑捆 紮扎 託托 鋪铺 舖铺 歐欧 鎊镑 圓圆 碼码
擁拥 齊齐 劑剂 藥药 醫医 療疗 衛卫 癒愈 藝艺 術术 畫画 廚厨 櫃柜 椅椅 燒烧 熱热 爐炉 冷冷 涼凉 濾滤
淨净 潔洁 衝冲 擊击 罩罩 簾帘 墊垫 襪袜 鞋鞋 褲裤 裙裙 衛卫 紡纺 織织 綿绵 棉棉 麻麻 絨绒 緞缎 縫缝
針针 鈕钮 釦扣 鏈链 鎖锁 鑰钥 匙匙 箋笺 夾夹 濱滨 漁渔 鹽盐 醬酱 蝦虾 魚鱼 雞鸡 鴨鸭 豬猪 牛牛 麥麦
飲饮 餅饼 糖糖 糧粮 穀谷 蔬蔬 葉叶 菜菜 莊庄 倫伦 莖茎 樹树 園园 場场 礦矿 煤煤 氫氢 氧氧 鹼碱 鎳镍
鉻铬 錳锰 鈦钛 鉛铅 鎢钨 鈷钴 鋰锂 鈉钠 鈣钙 鎂镁 銻锑 鉬钼 釩钒 鉑铂 鈀钯 噴喷 漆漆 塗涂 料料 劃划
畫画 圖图 標标 誌志 廣广 告告 頻频 寬宽 窄窄 尋寻 覓觅 雜杂 誌志 報报 刊刊 閱阅 覽览 讀读 筆笔 硯砚
墨墨 櫥橱 窗窗 鏡镜 鐳镭 射射 攝摄 錄录 聲声 響响 揚扬 擴扩 麥麦 視视 頻频 訊讯 機机 號号 頻频 撥拨
備备 齡龄 歲岁 屆届 屬属 舊旧 獎奖 勵励 罰罚 補补 償偿 賠赔 險险 盜盗 損损 壞坏 輕轻 剛刚 鋒锋 銳锐
鈍钝 尖尖 圓圆 錐锥 彎弯 曲曲 繞绕 纏缠 綁绑 繩绳 網网 籃篮 簍篓 籠笼 筐筐 罈坛 甕瓮 壇坛 盆盆 碗碗
筷筷 叉叉 勺勺 鏟铲 鍬锹 鎬镐 鋸锯 鑿凿 刨刨 銼锉 錯错 誤误 補补 遺遗 漏漏 嚴严 謹谨 慎慎 審审 核核
批批 準准 駁驳 拒拒 絕绝 終终 止止 繼继 續续 暫暂 緩缓 急急 迫迫 趕赶 遲迟 延延 誤误 尋寻 獲获 賺赚
虧亏 盈盈 損损 稅税 額额 欠欠 賒赊 償偿 還还 貸贷 借借 款款 項项 繳缴 納纳 減减 免免 額额 稱称 謂谓
義义 議议 儀仪 寧宁 蘭兰 嶺岭 陽阳 廈厦 鳳凤 慶庆 滬沪 遼辽 陝陕 雲云 瀋沈 閩闽 贛赣 瓊琼 晉晋 魯鲁
嶼屿 鄰邻 灘滩 濟济 縣县 鄉乡 莊庄 圳圳 頓顿 鑫鑫 匯汇 聚聚 創创 維维 偉伟 傑杰 瑪玛 麗丽 鴻鸿 騰腾
"""
TRADITIONAL = {}
for pair in _PAIRS.split():
    if len(pair) == 2 and pair[0] != pair[1]:
        TRADITIONAL[pair[0]] = pair[1]
_TABLE = str.maketrans(TRADITIONAL)
_HAS_TRADITIONAL = re.compile("[" + "".join(TRADITIONAL) + "]")


def to_simplified(text):
    """The text with its Traditional characters in their Simplified form."""
    if not text or not isinstance(text, str):
        return text
    return text.translate(_TABLE)


def has_traditional(text):
    return bool(text) and bool(_HAS_TRADITIONAL.search(text))


# Minguo (ROC) calendar of Taiwan: year 115 is 2026
_MINGUO_RE = re.compile(
    r"^(?:民國|民国)?\s*(\d{2,3})\s*(?:年|[/.\-])\s*(\d{1,2})\s*(?:月|[/.\-])\s*(\d{1,2})\s*日?$"
)


_MONTHS = {
    name: number
    for number, names in enumerate([
        ("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"), ("may",),
        ("jun", "june"), ("jul", "july"), ("aug", "august"), ("sep", "sept", "september"),
        ("oct", "october"), ("nov", "november"), ("dec", "december"),
    ], start=1)
    for name in names
}
_EN_MONTH_FIRST_RE = re.compile(r"^([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})$")
_EN_DAY_FIRST_RE = re.compile(r"^(\d{1,2})(?:st|nd|rd|th)?[\s\-]+([A-Za-z]{3,9})\.?,?[\s\-]+(\d{2}|\d{4})$")


def english_date_to_iso(text):
    """``"Dec 18, 2026"``, ``"18-Dec-2026"``, ``"18 December 2026"`` ->
    ``"2026-12-18"``, else None. Python reads month names in the language
    of the system (Chinese on a Chinese Windows): this does not."""
    text = (text or "").strip()
    match = _EN_MONTH_FIRST_RE.match(text)
    if match:
        month_name, day, year = match.groups()
    else:
        match = _EN_DAY_FIRST_RE.match(text)
        if not match:
            return None
        day, month_name, year = match.groups()
    month = _MONTHS.get(month_name.lower())
    year = int(year) + (2000 if len(year) == 2 else 0)
    day = int(day)
    if not month or not 1 <= day <= 31:
        return None
    return f"{year:04d}-{month:02d}-{day:02d}"


def minguo_to_iso(text):
    """``"115年11月27日"``, ``"民國115/11/27"`` -> ``"2026-11-27"``, else None."""
    match = _MINGUO_RE.match((text or "").strip())
    if not match:
        return None
    year, month, day = (int(group) for group in match.groups())
    if not 1 <= year <= 200 or not 1 <= month <= 12 or not 1 <= day <= 31:
        return None
    return f"{year + 1911:04d}-{month:02d}-{day:02d}"
