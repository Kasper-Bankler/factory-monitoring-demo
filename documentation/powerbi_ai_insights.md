# Suggested investigations in Power BI Desktop

The `FactInsights` query runs the OpenAI Responses API during Power BI Desktop
refresh. It reads `FactChecks` and `FactSensorSlots` and sends one small request
with one aggregate per room on the latest date. Temperature and humidity each
get their own average and change from the previous calendar day. A missing
comparison is sent as null. Statistical flags are optional and are omitted
in this demo. Worker identities and individual readings stay local.

1. Create an [OpenAI API key](https://platform.openai.com/api-keys) in a project
   with API billing enabled. API usage is billed on the OpenAI platform.
   In Windows, open **Edit environment variables for your account** and create
   a user variable named `OPENAI_API_KEY`. Enter the key there and reopen Power
   BI Desktop so its Python process can inherit the variable.
2. In Power BI Desktop, open **File → Options and settings → Options → Python
   scripting**. Select a local Python installation with pandas. This script has
   no other third-party dependency. To install pandas for a selected interpreter,
   run `path-to-python.exe -m pip install pandas` in PowerShell. This machine
   also has pandas in `C:\Users\kaspe\miniforge3\python.exe`.
3. Open **Transform data → New Source → Blank Query → Advanced Editor**. Paste
   the contents of [FactInsights.pq](../reports/FactInsights.pq), name the query
   `FactInsights`, and select **Close & Apply**. The script path already points
   to this checkout. The field names follow the guide's two fact queries.
   Microsoft documents Public privacy levels for sources involved in a Power
   Query Python step. If prompted, apply that setting only to the fictional
   demo sources listed for this query.
4. In Model view, create active, single-direction relationships from
   `DimRoom[room_id]` to `FactInsights[room_id]` and `DimDate[Date]` to
   `FactInsights[date]`. Put the dimension on the one side. Keep the facts
   connected through their shared dimensions.
5. Add a **Table** titled **Suggested investigations** on the overview. Use
   `DimRoom[room_name]`, then `FactInsights[summary]`, `FactInsights[evidence]`,
   and `FactInsights[recommended_review]`. Turn on value text wrap and turn off
   totals. To display the model's ranking, include `FactInsights[review_rank]`
   and sort it ascending. Compare the evidence for one room against your
   existing report measures with the same room and date filters.

The current dataset yields five rows dated January 25, 2016. Select that day
or a range that contains it. Room and date slicers filter the imported insights.
The text describes both measurement types together, so use it as a daily room
summary when the overview's measurement slicer is set to a single type.
Changing slicers does not make an API request. Power Query can evaluate the query
during preview or refresh. Once a request succeeds, a local cache reuses its
response when the inputs, prompt, schema, and model are identical. The cache
stores response text and a fingerprint. It contains no API key.

The model's output is a suggestion for human review. The schema constrains the
shape of the response, and the script checks that every supplied room and date
occurs exactly once. Check that any numerical claims match the report.

Refresh locally in Power BI Desktop for the demo. Scheduled Service refresh
with Python adds gateway and environment setup. See the
[Microsoft Power Query Python documentation](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-python-in-query-editor)
and [official OpenAI API documentation](https://developers.openai.com/api/reference/resources/responses/methods/create).
