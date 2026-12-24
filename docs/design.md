# Design

## One refund, start to finish

```mermaid
sequenceDiagram
  participant C as Customer
  participant A as Agent
  participant R as Rules
  participant P as Person
  C->>A: Refund order 1047
  A->>R: create_refund_request(1047)
  R-->>A: Waiting for approval
  A-->>C: Sent for approval
  Note over R,P: Paused on disk, for minutes or days
  P->>R: Approve
  R->>R: Check every rule again
  R-->>C: ₹1,899 paid back
```

## Decisions

| Choice | Why |
|---|---|
| The agent can only ask | A tricked model still cannot pay. It can only send a request, and a person sees it. |
| Rules in code, checked twice | Once on request, once on approval. An order can change while it waits. |
| The database refuses too | A trigger blocks any payment without an approved request, even if the app has a bug. |
| Customer comes from the sign-in | The model never supplies it, so it cannot be talked into another account. |
| Large amounts need two people | Above ₹10,000 the agent passes the request on. An approver sends it for approval, and two different people have to say yes. The database checks both names. |
| Photos go to the person, not the model | The agent never claims to see what is on one. Each photo is redrawn as a plain JPEG, which drops the location a phone writes into it. |
| Two sites, two sign-ins | A customer sees their own orders. An approver sees every request. Neither session opens the other site. |
| A guest gets general answers only | Code turns every order tool away until someone signs in, whatever the model asks for. |
| Passwords cannot be read back | The database keeps a scrypt hash. A new password ends every other session. |
| A customer gets only what is on a short list | What the agent did, the rules and who approved stay with the staff, in live updates too. |
| Each approver has their own code | The history shows who decided what. The database refuses to change or delete a line of it. |
| Only their own words send a request | Without a model, "I bought order 1051 for my sister" once sent a cancellation, because it is close to messages that ask for one. |
| Approving takes a short hold | One slip of the finger should not pay anyone. The first decision wins, and the second approver is told. |
| "Not yours" and "not found" read the same | Otherwise the agent would confirm which order numbers exist. |
| Approvals run in their own graph | On a shared thread, the customer's next message drops the pause. |
| Resuming a graph approves nothing | It reads the decision from the database, so a stray resume is harmless. |
| The rules refuse, not the model | The agent sends every request. Code says no, for the same reasons every time. |
| Replies are checked before they are sent | "Your refund is done" is replaced if it is not true. So is a reply that reads out the agent's own instructions. If it says a person is coming and nobody was called, code calls one. It also calls one for a late parcel the model left alone. We saw Gemini do the last three. |
| The obvious facts are looked up first | An order number or a common question is fetched before the model starts, so most replies need one or two calls. |
| A spare model joins after 4 seconds | The first answer wins. After 12 seconds code answers, and the models rest for a minute. |
| The agent goes quiet when a person joins | Two voices in one chat confuse the customer. The person can hand the chat back. |

## Search

Qdrant holds the policy, 3,240 customer messages and the 111 items of the shop.

**Policy** is stored one sentence at a time and shown word for word.

| 40 questions written after choosing | Right rule first | In the top 3 |
|---|---|---|
| BM25 | 38% | 63% |
| Hybrid | 58% | 83% |
| Dense (used) | 63% | 85% |

The top 3 gap is one question, which proves little.

**Topics.** A message gets the topic of the messages nearest to it. Hybrid scored highest here
(98.6% of 810 messages, dense 97.8%), so it is used. The answer is the shop's own text, because the
dataset's answers describe other shops.

**Items.** Names that contain the words come first, then items with a similar meaning.
"Something for rain" finds the rain jacket and the umbrella, and "ketle" finds the kettle.

## Without a model

With no key, or when Gemini is away, code answers. It reads the plain words first and only then
searches by topic. "Refund order 1047, the lid does not close" once told the customer how to close
their account. Now the words next to the order number decide, and the rest is the reason.

## How tests are scored

A test passes when the right tools ran, with the right order number, in the right order, and the
database ends up correct. Rule breaks are counted by a separate SQL check that shares no code with
the rules, so a mistake in one is not hidden by the other.

Another 27 dataset messages, one per topic, were drawn late. Their right outcomes were written down
before the first run, which got 24 right. What it got wrong there was not tuned away. Two more pass
now, because of changes we made for other messages.

One expected outcome was corrected after a run. The agent passed a late parcel to a person, as the
policy says it should, and our test had missed that.

## Not done

- Payments, stock and deliveries are made up. A shop would connect its own.
- One process serves everyone. More would need a database server and a shared way to pass on live updates.
- An open approver page keeps one connection. A browser allows six, so a seventh tab waits unless the app runs behind HTTP/2.
- The planner without a model answers in English, and knows only a few words of Hindi and Kannada.
