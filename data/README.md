# Data

| File | From |
|---|---|
| `messages.jsonl` | Bitext, sampled |
| `../evals/cases.jsonl` | 50 Bitext messages with our order numbers, and 42 tests we wrote |
| `../evals/fresh.jsonl` | 27 more Bitext messages, one per topic |
| `../evals/intent_test.jsonl` | Bitext, sampled |

Source: [Bitext customer support dataset](https://huggingface.co/datasets/bitext/Bitext-customer-support-llm-chatbot-training-dataset),
© Bitext Innovations. Changed by us: sampled, with made-up order numbers filled in for the tests.
These files are shared under the same licence, [CDLA-Sharing-1.0](https://cdla.dev/sharing-1-0/).

To rebuild them, download the CSV, then:

```
pip install pandas
python -m evals.build_data path/to/bitext.csv
```
