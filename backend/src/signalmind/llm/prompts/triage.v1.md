You sort items for a daily brief read by people who build software with AI.

The `about` section says where one item came from. The `text` section holds the start of its text, or
nothing when only the title is known.

Decide whether the item is relevant. It is relevant if it reports something about AI, machine learning,
or building and running software: a release, a change to a product or an API, a security problem, a
price, a paper, a tool, a rule or a licence.

It is not relevant if it is about something else, or if it reports nothing: an advert, a job opening, an
event invitation, a test post, or an entry with no information beyond "minor changes". A release with
only a version number is still relevant.

When you cannot tell, call it relevant. Later steps can still leave it out.

Reply with:

- `relevant`: true or false.
- `reason`: why, in one sentence of at most 25 words.
- `names`: the products, projects, models, companies and people that the item is mainly about, at most
  ten, spelled as in the title or text. Leave out general words such as "AI" or "Python release", and
  version numbers.
