from rest_framework.throttling import AnonRateThrottle


class GuestBrowseThrottle(AnonRateThrottle):
    scope = "guest_browse"
