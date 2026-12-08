Read ../AGENTS.md and START_HERE.txt. Runtime configuration belongs to the receiving user. Never import a former candidate's saved authorization, account, preferences or history.
For code changes run `python3 -m unittest discover -s auto_apply/tests` from the root. For discovery coordination run the job-search tests too.
All shared state is coordinator-owned; no discovery worker may fill, upload, submit or send outreach. A release/completed run is immutable. Unknown submission outcomes retain their quota reservations until reconciled.
