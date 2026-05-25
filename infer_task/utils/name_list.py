
white_user_tag_set = {"wangdongxu04", "ysy", "sxk"}
def hit_white_name_list(real_user_tag: str):
    for user_tag in white_user_tag_set:
        if real_user_tag == user_tag:
            return True
    return False