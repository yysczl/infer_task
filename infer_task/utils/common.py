import os

def is_alpha():
    return os.environ.get('IS_ALPHA', '0') == '1'

def is_product():
    return os.environ.get('IS_PRODUCT', '0') == '1'