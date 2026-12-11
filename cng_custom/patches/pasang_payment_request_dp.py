"""DP lewat Payment Request (keputusan 11 Des 2026): matikan Fetch Payment Schedule in Payment Request
dan beri role Purchase User dan Sales User hak membuat, men-Submit, dan membatalkan Payment Request. Lihat
cng_custom/setup/payment_request.py. Idempoten.
"""

from cng_custom.setup import payment_request


def execute():
	payment_request.pasang()
	print("Payment Request: Fetch Payment Schedule dimatikan, hak Purchase User dan Sales User dipasang")
