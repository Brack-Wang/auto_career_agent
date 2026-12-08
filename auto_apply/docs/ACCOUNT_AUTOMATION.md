# Accounts and recruiting verification

Use only the receiving user's explicitly selected account and current authorization. Pass the expected address explicitly to auth.py. A different signed-in identity requires resolution before filling.

Observe the current request, exact site origin, account, request ID, sender and expiry. A confirmation link/OTP must belong to that request and message. auth.py validates metadata and returns an offline next-action suggestion. It does not open mail or authenticate.

Keep credentials, OTP values, mail bodies and token-bearing links out of observations, templates, traces and ledgers. If a tool withholds a secret, do not recover it through another channel. Use supported manual takeover for tool-required steps. Treat CAPTCHA and hardware/identity challenges according to the tool's actual instructions.

Targeted verification-mail access must be authorized, including its normal read-status side effect if applicable. Sending, drafting, deleting, moving or bulk relabeling mail requires separate explicit instructions. Complete verification and return to the original site to observe the result. Verification success alone is not a job application receipt.
