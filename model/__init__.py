"""
Model 模块 - pMobile3 自动化数据采集
==========================================
将 main.py 拆分为独立模块，每个功能对应一个文件。
"""

from .config import (
    DEVICE_SERIAL,
    APP_PACKAGE,
    CODE_API_URL,
    DATA_API_URL,
    MUMU_PATH,
    LOG_DIR,
    DELAY_MIN,
    DELAY_MAX,
    USE_HTTP_MODE,
    DEBUG_KEEP_ALIVE,
    random_sleep,
    parse_accounts,
    parse_serials,
    setup_logging,
    logger,
    global_login_lock,
)

from .elements import (
    ID_USERNAME,
    ID_LOGIN_BTN,
    ID_PASSWORD_CONTAINER,
    ID_PASSWORD_CLASS,
    ID_PASSWORD_BOUNDS,
    ID_AGREE_TERMS,
    ID_REDIRECT_BTN,
    ID_OTP_INPUT,
    ID_2FA_OK,
    ID_2FA_ERROR_OK,
    ID_AGREE_BTN,
    ID_HOME_SCREEN,
    ID_POSITION_BTN,
    ID_NAV_TITLE_ITEM,
    ID_NAV_TRADE_TEXT,
    ID_NAV_MY_TEXT,
    ID_NAV_MARKET_TEXT,
    ID_REFRESH_BTN,
    ID_HIDE_SHOW_BTN,
    ID_ACCOUNT_NO,
    ID_PORTFOLIO_VAL,
    ID_CASH_BALANCE,
    ID_NO_POSITION,
    ID_FUND_TRF,
    ID_MARKET_VALUE,
    ID_CASH_FLOW,
    ID_CAPITAL,
    ID_AVAI_VALUE,
    ID_IPo_TAB_NEW,
    ID_SUBSCRIBE_TAB,
    ID_ORDER_RECORD,
    ID_STOCK_NAME,
    ID_STOCK_SYMBOL,
    ID_STOCK_ITEM,
    ID_ISSUE_PRICE,
    ID_OFFER_PRICE,
    ID_TRADE_BTN,
    ID_QTY_SELECTOR,
    ID_QTY_LOTS,
    ID_QTY_QUANTITY,
    ID_QTY_AMOUNT,
    ID_PLAN_SELECTOR,
    ID_PLAN_MARGIN,
    ID_FEE_TEXT,
    ID_TOTAL_AMOUNT,
    ID_DEPOSIT_REQ,
    ID_ACCEPT_BTN,
    ID_CONFIRM_BTN,
    ID_BACK_BTN,
    ID_RECORDS_TAB,
    ID_ALLOT_RESULT_TAB,
    ID_IPO_ITEM_NAME,
    ID_IPO_ITEM_CODE,
    ID_IPO_ITEM_QTY,
    ID_IPO_ITEM_AMOUNT,
    ID_IPO_ITEM_STATUS,
    ID_WITHDRAW_BTN,
    ID_WITHDRAW_CONFIRM,
    ID_PROFILE_ITEM,
    ID_COUPON_ENTRY_TEXT,
    ID_COUPON_CONTAINER,
    IPO_STOCK_CODE,
    PKG,
)

from .utils import (
    wait_for,
    xml_get_text,
    safe_click,
    get_2fa_code,
)

from .device import (
    connect_emu,
    connect_direct,
    auto_init_device,
    start_app,
)

from .login import (
    login,
)

from .position import (
    navigate_to_position,
    parse_holdings,
)

from .data import (
    save_data,
)

from .position import (
    get_data,
)

from .watcher import (
    setup_watchers,
)

from .coupon import (
    fetch_coupons,
)

from .ipo import (
    fetch_ipo_orders,
    subscribe_ipo,
)

from .collector import (
    collect_account,
    report_failed_data,
    collect_batch,
    collect,
)

from .server_funcs import (
    start_server,
)

__all__ = [
    # config
    "DEVICE_SERIAL", "APP_PACKAGE", "CODE_API_URL", "DATA_API_URL", "MUMU_PATH",
    "LOG_DIR", "DELAY_MIN", "DELAY_MAX", "USE_HTTP_MODE", "DEBUG_KEEP_ALIVE",
    "random_sleep", "parse_accounts", "parse_serials", "setup_logging", "logger", "global_login_lock",
    # elements
    "ID_USERNAME", "ID_LOGIN_BTN", "ID_PASSWORD_CONTAINER", "ID_PASSWORD_CLASS", "ID_PASSWORD_BOUNDS",
    "ID_AGREE_TERMS", "ID_REDIRECT_BTN",
    "ID_OTP_INPUT", "ID_2FA_OK", "ID_2FA_ERROR_OK", "ID_AGREE_BTN",
    "ID_HOME_SCREEN", "ID_POSITION_BTN", "ID_NAV_TITLE_ITEM", "ID_NAV_TRADE_TEXT", "ID_NAV_MY_TEXT", "ID_NAV_MARKET_TEXT",
    "ID_REFRESH_BTN", "ID_HIDE_SHOW_BTN",
    "ID_ACCOUNT_NO", "ID_PORTFOLIO_VAL", "ID_CASH_BALANCE", "ID_NO_POSITION",
    "ID_FUND_TRF", "ID_MARKET_VALUE", "ID_CASH_FLOW", "ID_CAPITAL",
    "ID_AVAI_VALUE", "ID_IPo_TAB_NEW", "ID_SUBSCRIBE_TAB", "ID_ORDER_RECORD",
    "ID_STOCK_NAME", "ID_STOCK_SYMBOL", "ID_STOCK_ITEM", "ID_ISSUE_PRICE", "ID_OFFER_PRICE", "ID_TRADE_BTN",
    "ID_QTY_SELECTOR", "ID_QTY_LOTS", "ID_QTY_QUANTITY",
    "ID_QTY_AMOUNT", "ID_PLAN_SELECTOR", "ID_PLAN_MARGIN", "ID_FEE_TEXT", "ID_TOTAL_AMOUNT",
    "ID_DEPOSIT_REQ", "ID_ACCEPT_BTN", "ID_CONFIRM_BTN", "ID_BACK_BTN",
    "ID_RECORDS_TAB", "ID_ALLOT_RESULT_TAB",
    "ID_IPO_ITEM_NAME", "ID_IPO_ITEM_CODE", "ID_IPO_ITEM_QTY",
    "ID_IPO_ITEM_PLAN", "ID_IPO_ITEM_AMOUNT", "ID_IPO_ITEM_STATUS",
    "ID_WITHDRAW_BTN", "ID_WITHDRAW_CONFIRM",
    "ID_PROFILE_ITEM", "ID_COUPON_ENTRY_TEXT", "ID_COUPON_CONTAINER",
    "IPO_STOCK_CODE", "PKG",
    # utils
    "wait_for", "xml_get_text", "safe_click", "get_2fa_code",
    # device
    "connect_emu", "connect_direct", "auto_init_device", "start_app",
    # login
    "login",
    # position
    "navigate_to_position", "parse_holdings",
    # data
    "save_data",
    # position
    "get_data",
    # watcher
    "setup_watchers",
    # coupon
    "fetch_coupons",
    # ipo
    "fetch_ipo_orders", "subscribe_ipo",
    # collector
    "collect_account", "report_failed_data", "collect_batch", "collect",
    # server
    "start_server",
]
