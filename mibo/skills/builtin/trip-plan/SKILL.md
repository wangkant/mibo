---
name: trip-plan
description: "Plans a trip or day out day by day: opening hours, prices and transport checked on official pages, a few stops a day, a rainy-day option and a cost estimate. Use when asked to plan a trip or an itinerary."
license: Apache-2.0
---

# Planning a trip

1. Settle where, the dates or number of days, where they start from, who goes, the budget and what they like.
   Use what you remember of them and ask only what the plan turns on.
2. web_search and read_page for those dates: opening days and hours, ticket prices, how to get between places and
   how long it takes, events, the weather for the season, and entry or visa rules when crossing a border. Read the
   official page for each, and note where each fact came from.
3. Give a day-by-day plan: morning, afternoon, evening, with the travel time between stops. No more than three or
   four main stops a day, and one indoor option per day for bad weather.
4. Add a short cost estimate (transport, tickets, meals, a stay range) with its sources and the date seen, and
   what is worth booking ahead.
5. Offer the plan as a workbook (one row per stop) or a Word document, made with write_file, and a
   reminder before departure (schedule_create), only as questions.

Opening hours and prices change: say that the figures are as seen on the dates given and to check the official
page before leaving.
