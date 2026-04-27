"""
元素ID常量模块 - App UI 元素 resource-id 定义
"""

import os

# 从 config 导入 PKG，避免循环依赖
from .config import PKG

# ─── 元素 ID 常量 ──────────────────────────────────────────
# 登录界面 (新版本 v2)
ID_USERNAME      = f"{PKG}:id/edtPhone"          # 手机号输入框
ID_LOGIN_BTN     = f"{PKG}:id/layoutButtonLogin" # 登录按钮
# 密码框
ID_PASSWORD_CONTAINER = f"{PKG}:id/tlContentPassWord"  # 密码输入区域容器
ID_PASSWORD_CLASS = "android.widget.LinearLayout"      # 密码框容器 class
ID_PASSWORD_BOUNDS = [48, 939, 1032, 1102]              # 密码框兜底坐标 [left, top, right, bottom]
# 同意条款
ID_AGREE_TERMS   = f"{PKG}:id/cbTermPolicy"       # 同意条款复选框
# 登录后弹窗：跳转第三方 App 确认
ID_REDIRECT_BTN  = f"{PKG}:id/btnRedirect"
# 2FA 验证码输入框
ID_OTP_INPUT     = f"{PKG}:id/txtOTP"
ID_2FA_OK        = f"{PKG}:id/btn_ok"
ID_2FA_ERROR_OK  = "android:id/button3"  # 验证码错误弹窗的「確定」按鈕
# 条款细则弹窗
ID_AGREE_BTN     = f"{PKG}:id/agree_btn_accept"
# 主界面
ID_HOME_SCREEN   = f"{PKG}:id/myPortfolio"                # 主界面投资组合容器（新版主界面判断依据）
# 主界面底部导航
ID_POSITION_BTN  = f"{PKG}:id/menu_outstanding_position"  # 旧版仓底按钮（保留兼容）
ID_NAV_TRADE_TEXT = "交易"                                  # 新版底部导航「交易」文字
ID_NAV_MY_TEXT = "我的"                                      # 新版底部导航「我的」文字
ID_NAV_TITLE_ITEM = f"{PKG}:id/tv_title_item"              # 底部导航标签 resource-id
# 界面刷新按钮
ID_REFRESH_BTN   = f"{PKG}:id/refresh_icon"
# 交易页面：隐藏/显示资产数据切换按钮
ID_HIDE_SHOW_BTN = f"{PKG}:id/ivHideOrShowBuyingPower"
# 交易页面：持仓/股票/暗盘 Tab
ID_TRADE_POSITION_TABS = f"{PKG}:id/tabLayoutTrade"      # 持仓页 Tab 容器
TRADE_TAB_POSITION_TEXT = "持仓"
ID_TRADE_SCREEN_TABS = f"{PKG}:id/tabLayoutTradeScreen"  # 股票/暗盘 Tab 容器
TRADE_TAB_STOCK_TEXT = "股票"
TRADE_TAB_DARK_TEXT = "暗盘"
# 交易页面：仓底数据字段（新版）
ID_ACCOUNT_NO    = f"{PKG}:id/tvCashPlusValue"   # 账户号（旧定位，保留兼容）
ID_ACCOUNT_NO_ALT = f"{PKG}:id/tvMarginValue"    # 账户号（新版实际值，如 M546415）
ID_PORTFOLIO_VAL = f"{PKG}:id/tvPortfolioValue"  # 投资组合总值
ID_CASH_BALANCE  = f"{PKG}:id/tvCashBalanceValue"  # 总现金结余金额
# 持仓列表
ID_NO_POSITION   = f"{PKG}:id/tvPageNotData"     # 「您现时没有任何持仓」
ID_HOLDING_NAME = f"{PKG}:id/tvProductName"      # 持仓名称
ID_HOLDING_SYMBOL = f"{PKG}:id/tvSymbolDisplay"  # 持仓代码展示（如 HKEx: 2476）
ID_HOLDING_FIRST_BAR = f"{PKG}:id/tvTradeFirstControlBar"   # 数量/市值 标题栏
ID_HOLDING_SECOND_BAR = f"{PKG}:id/tvTradeSecondControlBar" # 现价/平均价格 标题栏
ID_HOLDING_THIRD_BAR = f"{PKG}:id/tvTradeThirdControlBar"   # P/L 标题栏
ID_HOLDING_METRIC_TITLE = f"{PKG}:id/tvTitle"    # 标题栏下第一行值
ID_HOLDING_METRIC_CONTENT = f"{PKG}:id/tvContent"  # 标题栏下第二行值
ID_HOLDING_CONTAINER = f"{PKG}:id/container"       # 普通持仓列表区域容器
ID_DARK_HOLDING_CONTAINER = f"{PKG}:id/viewPaperTrade"  # 暗盘持仓区域容器
# 旧版字段（保留，暂未使用）
ID_FUND_TRF      = f"{PKG}:id/fundTRF"
ID_MARKET_VALUE  = f"{PKG}:id/marketValue"
ID_CASH_FLOW     = f"{PKG}:id/cashFlow"
ID_CAPITAL       = f"{PKG}:id/capital"
ID_AVAI_VALUE    = f"{PKG}:id/avaiValue"

# --- 新股认购 (IPO) 元素 ---
ID_NAV_MARKET_TEXT = "市场"                          # 底部导航「市场」文字
ID_NAV_TITLE_ITEM = f"{PKG}:id/tv_title_item"      # 底部导航标签 resource-id
ID_IPo_TAB_NEW    = "新股"                           # 市场页面「新股」Tab 文字
# ── 新股页面（市场 → 新股）─
ID_SUBSCRIBE_TAB  = f"{PKG}:id/tvNameIndices"       # 「认购中」Tab → 进入可认购列表
ID_ORDER_RECORD   = f"{PKG}:id/tvIpoMenuName"       # 「认购记录」Tab → 进入认购记录页
# ── 可认购股票列表 ──
ID_STOCK_NAME     = f"{PKG}:id/tvNameMarket"        # 股票名称
ID_STOCK_SYMBOL   = f"{PKG}:id/tvSymbol"            # 股票代码
ID_STOCK_ITEM     = f"{PKG}:id/lnItem"              # 股票列表项
ID_ISSUE_PRICE    = f"{PKG}:id/tvIssuePrice"        # 招股价（可认购列表中的价格）
ID_SUBSCRIBING_CONTAINER = f"{PKG}:id/srlSubscribing"  # 认购中列表区域容器
# ── 认购详情页 ──
ID_IPO_DETAIL_SCROLL = f"{PKG}:id/scrollView"       # 认购详情页主滚动容器
ID_OFFER_PRICE    = f"{PKG}:id/tvOfferPrice"        # 认购详情页实际招股价
ID_TRADE_BTN      = f"{PKG}:id/tvTrade"             # 立即认购按钮
ID_QTY_SELECTOR   = f"{PKG}:id/tvChooseQty"         # 认购数量「请选择」
ID_QTY_LOTS       = f"{PKG}:id/tvItemLots"           # 数量单位 (如 "1", "2")
ID_QTY_QUANTITY   = f"{PKG}:id/tvItemQuantity"       # 认购数量 (如 "100", "200")
ID_QTY_AMOUNT     = f"{PKG}:id/tvItemAmount"         # 认购总额 (如 "65,493.91")
ID_QTY_SHEET      = f"{PKG}:id/design_bottom_sheet"  # 数量选择弹窗容器
ID_QTY_LIST       = f"{PKG}:id/rcvSelectSubscribing" # 数量选择弹窗列表容器
ID_PLAN_SELECTOR  = f"{PKG}:id/tvChoosePlan"        # 付款方式「请选择」
ID_PLAN_MARGIN    = f"{PKG}:id/tvMarginPlan"         # 90% 孖展选项
ID_FEE_TEXT       = f"{PKG}:id/tvHandlingFee"        # 手续费 (如 "$68")
ID_TOTAL_AMOUNT   = f"{PKG}:id/tvAmount"             # 总数/总金额 (如 "$65,493.91")
ID_DEPOSIT_REQ    = f"{PKG}:id/tvRequiredDeposit"    # 需存入金额
ID_ACCEPT_BTN     = f"{PKG}:id/btnOkDialog"          # 接受条款弹窗「接受」
ID_CONFIRM_BTN    = f"{PKG}:id/tvConfirm"            # 最终确认「确认」
ID_BACK_BTN       = f"{PKG}:id/ivBack"               # 返回按钮

# --- 新股认购记录 & 取消 元素 ---
ID_RECORDS_TAB    = f"{PKG}:id/tvSubsOrder"         # 认购记录页的「认购」Tab
ID_ALLOT_RESULT_TAB = f"{PKG}:id/tvAllotResult"      # 中签 Tab
ID_ORDER_SUBS_LIST = f"{PKG}:id/rcvOrderSubsOrder"   # 认购记录-认购 列表容器
ID_ALLOT_RESULT_LIST = f"{PKG}:id/rcv_AllotResult"   # 认购记录-中签 列表容器
# ── 认购记录列表项（实际元素）──
ID_IPO_ITEM_NAME   = f"{PKG}:id/tvItemIpoName"       # 名称 (如 "思格新能源...")
ID_IPO_ITEM_CODE   = f"{PKG}:id/tvItemIpoMarketAndCode" # 代码 (如 "HK: 6656")
ID_IPO_ITEM_QTY    = f"{PKG}:id/tvItemIpoQuantity"    # 数量 (如 "200")
ID_IPO_ITEM_PLAN   = f"{PKG}:id/tvItemIpoPlanName"    # 方式 (如 "90% 孖展")
ID_IPO_ITEM_AMOUNT = f"{PKG}:id/tvItemIpoAmount"      # 金额 (如 "$65,493.91")
ID_IPO_ITEM_STATUS = f"{PKG}:id/tvItemIpoStatus"      # 状态 (如 "等待处理" / "已取消")
ID_ALLOT_ITEM_NAME = f"{PKG}:id/tvStockNameRow"       # 中签列表名称
ID_ALLOT_ITEM_CODE = f"{PKG}:id/tvStockMarketAndCodeRow" # 中签列表代码
ID_ALLOT_ITEM_PRICE = f"{PKG}:id/tvOfferPriceRow"     # 中签列表招股价
ID_ALLOT_ITEM_SUB_QTY = f"{PKG}:id/tvSubQtyRow"       # 中签列表认购数量
ID_ALLOT_ITEM_QTY = f"{PKG}:id/tvAllotQtyRow"         # 中签数量
ID_WITHDRAW_BTN   = f"{PKG}:id/tvWithdraw"           # 取消认购按钮
ID_WITHDRAW_CONFIRM = f"{PKG}:id/tvAmendOrWithDraw"  # 取消确认弹窗「取消」

# 配置项解析
IPO_STOCK_CODE   = os.getenv("IPO_STOCK_CODE", "").strip()

# APK_PATH 在 config.py 中定义

# 广告关闭按钮 (登录后可能出现的广告)
ID_AD_CLOSE_BTN  = f"{PKG}:id/tvCancel"  # 新版包名广告关闭按钮
ID_AD_CLOSE_BTN_OLD = "com.tdt.pmobile3.phk:id/tvCancel"  # 旧版包名广告关闭按钮

# --- 优惠券 ---
ID_PROFILE_ITEM = f"{PKG}:id/tvItemProfile"  # 我的页面条目文本
ID_COUPON_ENTRY_TEXT = "电子优惠券"
ID_COUPON_PAGE_TITLE = f"{PKG}:id/tvOptionsActivation"  # 优惠券页标题
ID_COUPON_TAB_MY = "tab_mycoupon"
ID_COUPON_TAB_USED = "tab_used"
ID_COUPON_CONTAINER = "mycoupon"
