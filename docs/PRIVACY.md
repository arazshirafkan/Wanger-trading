# Privacy

What the software does with personal data. Whoever runs an installation is responsible for it and must publish a notice of
their own that fits their country; this page is the technical basis for one, not a legal text.

## What is stored

| Data | Why | Until |
|---|---|---|
| Email address, name, language, time zone, base currency | The account | You delete the account |
| Password as an Argon2id hash; two-step secret, encrypted | Sign-in | Same |
| Sessions: hash of the token, browser name, times | Sign-in and the device list | They end, or you end them |
| Trades, plans, portfolios, watchlists, alerts, drawings, strategies, research, images | The service itself | You delete them, or the account |
| Security events of the account | To notice misuse | You delete the account |
| Daily use of limited features | Limits of the plan | You delete the account |

Location and camera data are removed from uploaded images. The access log holds times, routes and durations, not
addresses, email addresses or contents. Addresses are used in memory, or in Redis, only to limit attempts.

There is no tracking, advertising or analytics. One cookie keeps you signed in; the browser also stores your language and
theme.

## What leaves the server

| Receiver | What | When |
|---|---|---|
| Market-data and currency sources | Symbol and time range; never who asks | Whenever prices are needed |
| Google | The sign-in itself | Only if you choose it |
| The operator's mail server | Your address and the message | Confirming, resetting, alerts by email |
| A remote language model | Your question and the listed facts, without name or email address | Only if one is connected **and** you agreed in Settings |

## Your control

Settings offers a download of all your entries as a file (images are downloaded from their trades), a list of signed-in devices, and deletion of the account with all its rows and
files. Backups made earlier keep the data until the operator deletes them.
