# AI policy

## What it does

The researcher answers in three layers, always in this order:

1. **Facts.** Fixed code collects numbers from the user's journal, risk settings, positions, backtests and market data.
   Each has an identifier, a source and a time.
2. **Readings.** Fixed rules explain the facts, for example that a sample is too small.
3. **Model text, optional.** If the operator has configured a language model, it may explain the same facts.

The first two work without any model, and the interface says when none is connected.

## Checks on a model's answer

The answer is discarded, and the reason shown, when:

- it is not in the required form;
- a number does not match a fact cited in the same statement, allowing for rounding; a percentage must be a hundred times the
  stored fraction;
- a statement of fact has no citation, or any statement cites a fact that does not exist;
- it promises profit or safety.

What remains is shown as fact, interpretation or speculation, together with the model and the prompt version. These
checks do not prove that reasoning is right, and the interface does not claim so.

## Data and consent

- A model on the operator's own machine (`WANGER_AI_IS_LOCAL=true`) needs no consent, because nothing leaves.
- For any other model the user must agree first, in Settings. Consent can be withdrawn there at any time.
- Only the question and the fact sheet are sent: no name, email address or journal
  notes. The sheet can contain names you gave to portfolios, accounts and strategies.
- Text from users is treated as data in the prompt, and the model has no tools, so it cannot act.

## Limits

- Requests per day by plan, and `WANGER_AI_DAILY_COST_LIMIT_USD` for the whole server. For a remote model with prices set,
  a ceiling of 0 allows no spending.
- No trade signals, no price forecasts, no orders. The model cannot reach the paper-trading module.
- Services operated from Iran are not used, as the product owner requires.

## Free ways to connect a model

Any OpenAI-compatible endpoint works. [Ollama](https://ollama.com) on your own computer is free and private; the settings
are in [.env.example](../.env.example). It was tested with real models on a computer without a graphics card
(four processor cores):

| Model | Result |
|---|---|
| `gemma3:4b` | Usable in English and Persian. 9 of 10 answers accepted at the first attempt, 8 to 71 seconds each; the one refusal was a harmless wording that is accepted now |
| `qwen2.5:3b` | Usable in English, not in Persian: its Persian sentences made no sense although the numbers were right |

Those tests led to three corrections: the model now receives finished sentences instead of raw fractions, must name the
source of every sentence, and may not put a percent sign on a fraction. Small models still interpret clumsily, for example
calling a result "low" without a reason. The facts and rule-based readings above their text do not have that weakness.
