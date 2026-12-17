package engine

import "fmt"

// The v1 schema is a flat object. Check fields in contract order, never map order.
func schema(body Body) Check {
	for _, key := range []string{"id", "name", "sync_state"} {
		value, found := body[key]
		kind := "missing"
		if found {
			switch value.(type) {
			case string:
				continue
			case nil:
				kind = "null"
			case bool:
				kind = "boolean"
			case []any:
				kind = "array"
			case map[string]any:
				kind = "object"
			default:
				kind = "number"
			}
		}
		prefix := "$." + key + " → "
		return Check{"Response schema", prefix + "string", prefix + kind, false}
	}
	return Check{"Response schema", "Valid", "Valid", true}
}

func syncContact(s Snapshot, mock Fixture) Result {
	req := Step{Name: "Request sent", Detail: "POST " + s.Request.Path, Kind: "Request",
		Headers: map[string]string{"Content-Type": "application/json"}, Body: s.Request.Body}
	clock := timing("Response time", mock.Latency, s.Deadline)
	if !clock.Passed {
		// Stop at the virtual deadline. There is no HTTP response to validate.
		clock.Actual = fmt.Sprintf("No reply by %d ms", s.Deadline)
		failed := true
		timeout := Step{Name: "Deadline reached", At: s.Deadline, Detail: "No HTTP response",
			Kind: "Timeout details", Headers: map[string]string{}, Failed: &failed,
			Body: Body{"deadline_ms": s.Deadline, "simulated_latency_ms": mock.Latency, "response": nil}}
		return Result{Title: "Request timed out", Duration: s.Deadline, Focus: 1,
			Diagnosis: fmt.Sprintf("No response by %d ms. The CRM would take %d ms, so the write outcome is unknown.", s.Deadline, mock.Latency),
			Checks:    []Check{clock}, Steps: []Step{req, timeout}}
	}
	status := map[int]string{201: "201 Created", 401: "401 Unauthorized", 429: "429 Too Many Requests"}
	code := Check{"HTTP status", status[s.Baseline.Status], status[mock.Status], s.Baseline.Status == mock.Status}
	out := Result{Duration: mock.Latency, Focus: 1, Checks: []Check{clock, code}}
	switch mock.Status {
	case 201:
		shape := schema(mock.Body)
		out.Checks = append(out.Checks, shape)
		if shape.Passed {
			out.Title = "Contact created"
			out.Diagnosis = fmt.Sprintf("The CRM saved %s as %s.", s.Request.Body["name"], mock.Body["id"])
		} else {
			out.Title = "Response schema mismatch"
			out.Diagnosis = fmt.Sprintf("The CRM returned %s. Expected %s, got %s.", code.Actual, shape.Expected, shape.Actual)
		}
	case 401:
		out.Title = "Session expired"
		out.Diagnosis = fmt.Sprintf("Expected %s, got %s. This fixture simulates an expired CRM session.", code.Expected, code.Actual)
	case 429:
		out.Title = "Rate limit exceeded"
		out.Diagnosis = fmt.Sprintf("Expected %s, got %s. Retry after %s seconds.", code.Expected, code.Actual, mock.Headers["Retry-After"])
	}
	out.Passed = passed(out.Checks)
	failed := !out.Passed
	headers := map[string]string{"Content-Type": "application/json"}
	for k, v := range mock.Headers {
		headers[k] = v
	}
	out.Steps = []Step{req, {Name: "Response received", At: mock.Latency, Detail: code.Actual, Kind: "Response",
		Headers: headers, Body: mock.Body, Failed: &failed}}
	return out
}
