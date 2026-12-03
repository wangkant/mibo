---
name: fill-web-form
description: Fills in a web form from a document or notes the person points to, a few fields at a time, leaving unknown fields empty and listing them. Use when asked to fill in an online form, booking or application.
license: Apache-2.0
---

# Filling a web form

Work with read_file, open, look and act. Never invent an answer, and never submit on your own.

1. Read the source first: read_file the document they named, all of it. Note each value with where it came from.
2. Open the form where they can see it (open with show true, or the page already in front) and call look with
   filter interactive to list the fields; a long form comes in parts, read on with from. When the site needs a
   sign-in, use sign_in_to_site: they sign in themselves.
3. Match fields to values and fill them with act (type, select_option, click), a few steps at a time, each step's
   `what` naming the field. A field the document does not answer stays empty and goes on a list for them. Upload a
   file with act (upload_file) only when they named that file.
4. A password, a verification code, an ID number they did not give for this form, and payment details are typed
   by them. Stop there and say which field is waiting.
5. A button that only moves to the form's next page is not the submit: look again and go on filling. Before the
   final submit, list what was filled and what is empty.

End with what was filled, what was left for them and whether it was submitted, taken from what the page showed.
