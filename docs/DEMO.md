# Demo script (about 3 minutes)

Start the server in replay mode: `.venv\Scripts\python -m payanam.api.main`, then open http://127.0.0.1:8000.

1. **Ask.** Type "Chennai to Madurai with a budget of 15,000". Point out that it asks three questions at most.
2. **Plan.** Choose "2 adults" and "Temple", then make the plan. Show "What we assumed" and the "Simulated" labels. Approve it.
3. **Weak points.** Open the tab. Say that the delay chances are assumptions.
4. **Break it.** Trigger disruption, pick the outbound ride, and find a fix. Show the offers, the reason, and the two plans side by side.
5. **Say no.** Reject it once to see the next option.
6. **Pull the plug.** Stop the server with Ctrl+C, start it again and reload the page. The repair is still waiting. Accept it.
7. **Break it again.** Describe it in words: "the Meenakshi temple is closed". The second repair builds on the first.
8. **History.** Show every version and what caused it.

If you are asked "where is the AI?": with a Groq key, the model reads the request and picks the offers. Python prepares the options, checks every rule and chooses the winner, so the model cannot break the budget.
