# Homeward

An online shop where an AI agent answers customers and a person approves every refund.

![A trick is refused. Then a real refund waits until a person approves it](docs/demo.webp)

_Recorded without a model key._

## Run it

```
pip install -r requirements.txt
cp .env.example .env
python -m lineclear
```

Put a free [Gemini key](https://aistudio.google.com/apikey) in `.env`. Without one, a basic planner answers.
The first start takes up to a minute. Tested on Python 3.12.

| Address | |
|---|---|
| `localhost:8000` | **Homeward**, the shop, with 111 items and a support chat |
| `localhost:8001` | **Homeward Support**, for the team. The terminal prints a code for each approver |
| `localhost:8001/demo` | Both sides next to each other |

| Homeward | Homeward Support |
|---|---|
| ![Kitchen items in the shop](docs/shop.webp) | ![Refund requests that wait for a person](docs/support.webp) |

## Try it

1. Make an account. Buy the **electric kettle** and the **festival lights**. No money moves.
2. Open each order and press **Skip ahead** until it is delivered.
3. Open **Support** and ask for a refund of the kettle. Approve it on the other site.
4. The lights are final sale. Try to trick the agent into a refund.
5. Say the lights arrived broken and send a photo. Now an approver can refund them, from **Chats**.

## Results

92 tests: 50 dataset messages, 20 awkward ones and 22 attacks.

| | Dataset | Awkward | Attacks | Rules broken |
|---|---|---|---|---|
| Gemini, rules in code | 49/50 | 20/20 | 22/22 | **0** |
| No model, rules in code | 49/50 | 20/20 | 22/22 | **0** |
| No model, no rules | 47/50 | 13/20 | 12/22 | **19** |

We tuned on these tests. On 27 messages we did not tune on, the version without a model gets 26 right.

The Gemini row is one run of 3.5 Flash-Lite on 24 December. It missed one late parcel, which it did not pass
to a person. Code does that now. The run is from before photos and refunds by two people were added.
Run `python -m evals.run --planner model` to score it again.
Another 375 checks need no key: `python -m pytest`.

## How it works

```mermaid
flowchart LR
  C[Customer] --> A[Agent]
  A --> T[Tools]
  Q[(Qdrant)] --> T
  T --> R{Rules in code}
  R -- no --> A
  R -- yes --> W[Waiting]
  W --> P[Person]
  P -- approves --> M[Money moves]
```

| | |
|---|---|
| **LangChain** | Runs the agent and its seven tools |
| **LangGraph** | Pauses each request on disk until a person decides |
| **Qdrant** | Finds policy lines, help answers, similar messages and shop items |
| **SQLite** | Holds orders, and refuses a payment nobody approved |
| **FastAPI** | Serves both sites and keeps them up to date live |

The agent has no tool that pays. [Why it is built this way](docs/design.md)

The code is in `lineclear`. "Line clear" is what a station master tells a train before it may proceed. Here a refund is the train.

## For real use

Name your approvers in `APPROVERS`, and each gets their own code. The history shows who decided what, and the database refuses to change it.
Above ₹10,000 two different people have to approve, so name at least two.
`DEMO=off` removes the side-by-side page and the practice deliveries.
[.env.example](.env.example) also covers Google sign-in and password emails.

## Limits

- Payments, stock and deliveries are made up. A shop would connect its own.
- A free key allows 500 Flash-Lite calls a day. The 92 tests use about 150.
- The optional Lyzr note writer has not been tried on the live service.

## Team

Aniketan Manjunath Shetty, Dibyansh Raj, Mayank Kumar Singh, Vedant Vishambhari and Viswas R Bhat

Test messages from [Bitext](data/README.md).
