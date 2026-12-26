# Demo script (about 3 minutes)

Start the server in replay mode: `.venv\Scripts\python -m payanam.api.main`, then open http://127.0.0.1:8000.

1. **Ask.** Type "Chennai to Paris, budget 300,000". Point out that it asks only what is missing.
2. **Plan.** Pick 9 January 2027 as the first day and 13 January as the last day, set the adults to 2, choose "Museum", then make the plan. Show "Ways to get there" (no direct flight, so it offers changes), the hotel price range and the "Estimated" labels. Close the "Check these before you go" note.
3. **Change and choose.** Remove a place you do not like and click "Update my plan". Then click "Comfortable flights", then "Luxury stay, good food". Show how the price changes, and the airline and hotel names to look up. Say that the names are real and the prices are typical ranges. Approve one, then download the PDF.
4. **Break it.** Trigger disruption, pick the outbound flight, and find a fix. Show the offers, the reason, and the two plans side by side.
5. **Say no.** Reject it once to see the next option.
6. **Pull the plug.** Stop the server with Ctrl+C, start it again and reload the page. The repair is still waiting. Accept it.
7. **Break it again.** Describe a place that is still in the plan: "the Orsay museum is closed". The second repair builds on the first.
8. **Change your mind.** Open the trip, click another plan, then "Use this plan instead".

If you are asked "where is the AI?": with a Groq key, the model reads the request and picks the offers. Python prepares the options, checks every rule and chooses the winner, so the model cannot break the budget.
