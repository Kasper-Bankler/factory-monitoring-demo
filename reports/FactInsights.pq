let
    // Edit this path if you move the project.
    ScriptPath = "C:\Users\kaspe\Documents\Kode\Uncensored\FactoryMonitoringDemo\scripts\powerbi_ai_insights.py",
    Checks = Table.AddColumn(
        Table.RenameColumns(
            Table.SelectColumns(FactChecks, {"room_id", "check_date", "is_missing", "is_deviation"}),
            {{"check_date", "date"}}
        ), "source", each "check", type text
    ),
    Sensors = Table.AddColumn(
        Table.RenameColumns(
            Table.SelectColumns(FactSensorSlots, {"room_id", "reading_date", "measurement_type", "sensor_value"}),
            {{"reading_date", "date"}}
        ), "source", each "sensor", type text
    ),
    Input = Table.TransformColumns(
        Table.Combine({Checks, Sensors}),
        {{"date", each Date.ToText(Date.From(_), [Format = "yyyy-MM-dd", Culture = "en-US"]), type text}}
    ),
    PythonCode = "import runpy#(lf)insights = runpy.run_path(" &
        Text.FromBinary(Json.FromValue(ScriptPath), TextEncoding.Utf8) &
        ")[""build_insights""](dataset)",
    Result = Python.Execute(PythonCode, [dataset = Input]),
    Insights = Result{[Name = "insights"]}[Value],
    Typed = Table.TransformColumnTypes(Insights, {
        {"room_id", type text}, {"date", type date}, {"priority", type text},
        {"summary", type text}, {"evidence", type text}, {"recommended_review", type text},
        {"requires_human_review", type logical}, {"review_rank", Int64.Type}
    }, "en-US")
in
    Typed
