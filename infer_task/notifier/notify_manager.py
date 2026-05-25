from notifier.dingding_webhook_notifier import DingDingWebHookNotifier
NOTIFY_TYPE_DINGDING_WEBHOOK = "dingding_webhook"
_notify_send_funcs = {
    NOTIFY_TYPE_DINGDING_WEBHOOK: DingDingWebHookNotifier
}

class NotifyManager(object):
    def __init__(self, notify_type, robot_name):
        self.notifier = None
        if (notifier := _notify_send_funcs.get(notify_type, None)) is not None:
            self.notifier = notifier(robot_name=robot_name)

    def send(self, notify_params: dict):
        if self.notifier is None:
            return
        self.notifier.prepare(notify_params)
        self.notifier.send()
