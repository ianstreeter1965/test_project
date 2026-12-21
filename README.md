# Personal time logger

Run with Python 3.9 or later (no additional packages required):

```sh
python3 app.py
```

Open http://127.0.0.1:8000. The server is available only on this computer.
Stop it with Ctrl+C. Data is saved in `time_log.sqlite3` next to the app;
back up that file to keep your data. Set the `TIME_LOG_DB` environment variable
to use a different database file.

First add users, projects (Capex or Opex), and activities under **Manage lists**.
Then save entries under **Time entry**. The date starts at the local system date
and changing it selects the corresponding day; the day can also be changed
manually. An end time earlier than the start time is treated as the next day;
equal times are zero minutes. Entries are attributed to their start date.

**Weekly summary** groups time by date, selected day, project and activity for
the Monday–Sunday week containing the chosen date. It can show all users or
filter to one user.
