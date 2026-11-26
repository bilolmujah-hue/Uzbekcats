from aiogram.fsm.state import State, StatesGroup


class Reg(StatesGroup):
    subscription = State()
    phone = State()


class AdForm(StatesGroup):
    cat_count = State()
    media_type = State()
    media = State()
    breed = State()
    breed_custom = State()
    age = State()
    health = State()
    gender = State()
    breeding = State()
    region = State()
    phone = State()
    currency = State()
    price = State()
    preview = State()


class Topup(StatesGroup):
    amount = State()
    receipt = State()


class AdminForm(StatesGroup):
    reject_ad_reason = State()
    reject_payment_reason = State()
    edit_value = State()
    balance_user = State()
    balance_amount = State()
    score = State()
