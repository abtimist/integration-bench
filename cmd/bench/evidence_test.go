package main

import (
	"bytes"
	"encoding/json"
	"io"
	"strings"
	"testing"

	"github.com/abtimist/integration-bench/internal/engine"
)

func exportedFailure(t *testing.T) (engine.Snapshot, engine.Report) {
	t.Helper()
	catalog, err := engine.Catalog()
	if err != nil {
		t.Fatal(err)
	}
	for _, spec := range catalog {
		if spec.Scenario.ID == "rate-limit" {
			report, err := engine.Execute(spec)
			if err != nil {
				t.Fatal(err)
			}
			return spec, report
		}
	}
	t.Fatal("rate-limit missing")
	return engine.Snapshot{}, engine.Report{}
}

func TestVerifyRecordedFailure(t *testing.T) {
	for _, test := range []struct {
		label, changed string
		change         func(*engine.Report)
	}{
		{"exact", "", func(*engine.Report) {}},
		{"different diagnosis", "result.checks", func(r *engine.Report) { r.Result.Checks[1].Actual = "401 Unauthorized" }},
		{"same verdict, different timing", "result.duration", func(r *engine.Report) { r.Result.Duration++ }},
		{"different baseline", "baseline.steps", func(r *engine.Report) { r.Baseline.Steps[1].Detail = "changed" }},
		{"different identity", "scenario", func(r *engine.Report) { r.Scenario = "healthy" }},
	} {
		t.Run(test.label, func(t *testing.T) {
			spec, original := exportedFailure(t)
			test.change(&original)
			data, err := json.Marshal(map[string]any{"evidence_version": 1, "snapshot": spec, "report": original})
			if err != nil {
				t.Fatal(err)
			}
			var buf bytes.Buffer
			code, err := run([]string{"verify"}, bytes.NewReader(data), &buf, io.Discard)
			if err != nil {
				t.Fatal(err)
			}
			var got verification
			if err := json.Unmarshal(buf.Bytes(), &got); err != nil {
				t.Fatal(err)
			}
			if got.Scenario != "rate-limit" || got.WorkflowPassed || !got.BaselinePassed || got.Checks[1].Actual != "429 Too Many Requests" {
				t.Fatal(got)
			}
			if test.changed == "" {
				if code != 0 || !got.Matched || len(got.Differences) != 0 {
					t.Fatal(code, got)
				}
			} else if _, ok := got.Differences[test.changed]; !ok || code != 1 || got.Matched || len(got.Differences) != 1 {
				t.Fatal(code, got)
			}
		})
	}
}

func TestVerifyNeedsCompleteExport(t *testing.T) {
	spec, report := exportedFailure(t)
	raw, err := json.Marshal(spec)
	if err != nil {
		t.Fatal(err)
	}
	saved, err := reportFields(report)
	if err != nil {
		t.Fatal(err)
	}
	// Dropping a required false value must never silently pass verification.
	delete(saved["result"].(map[string]any), "passed")
	incomplete, err := json.Marshal(map[string]any{"evidence_version": 1, "snapshot": spec, "report": saved})
	if err != nil {
		t.Fatal(err)
	}
	for _, test := range []struct {
		data    []byte
		message string
	}{
		{raw, "Export run"}, {incomplete, "complete v1 report"},
		{[]byte(`{"evidence_version":2}`), "unsupported evidence_version 2"},
		{raw[:10], "expected one JSON"}, {bytes.Repeat([]byte(" "), maxInput+1), "32 KiB"},
	} {
		var buf, diagnostic bytes.Buffer
		code, err := run([]string{"verify"}, bytes.NewReader(test.data), &buf, &diagnostic)
		if code != 2 || err == nil || !strings.Contains(err.Error(), test.message) || buf.Len() != 0 || diagnostic.Len() != 0 {
			t.Fatal(code, err, buf.String())
		}
	}
}

func TestVerifyUsesArchivedTiming(t *testing.T) {
	spec, original := exportedFailure(t)
	spec.Scenario.Latency++
	archived, err := engine.Execute(spec)
	if err != nil {
		t.Fatal(err)
	}
	verifyFile := func(saved engine.Report, want int) verification {
		t.Helper()
		data, err := json.Marshal(map[string]any{"evidence_version": 1, "snapshot": spec, "report": saved})
		if err != nil {
			t.Fatal(err)
		}
		var buf bytes.Buffer
		code, err := run([]string{"verify"}, bytes.NewReader(data), &buf, io.Discard)
		if err != nil || code != want {
			t.Fatal(code, err)
		}
		var got verification
		if err := json.Unmarshal(buf.Bytes(), &got); err != nil {
			t.Fatal(err)
		}
		return got
	}
	if got := verifyFile(archived, 0); !got.Matched {
		t.Fatal(got)
	}
	got := verifyFile(original, 1)
	d := got.Differences["result.duration"]
	if d.Recorded != float64(original.Result.Duration) || d.Replayed != float64(archived.Result.Duration) {
		t.Fatal(d)
	}
}

func TestVerifyMismatchSummary(t *testing.T) {
	for _, tt := range []struct {
		name   string
		change func(*engine.Snapshot)
		want   string
	}{
		{"expected failure", func(s *engine.Snapshot) {}, ""},
		{"unexpected success and timing change", func(s *engine.Snapshot) {
			s.Scenario = s.Baseline
			s.Scenario.ID = "rate-limit"
		}, "result.checks[1].actual (HTTP status)\n  recorded \"429 Too Many Requests\", replayed \"201 Created\""},
		{"same failure, new latency", func(s *engine.Snapshot) {
			s.Scenario.Latency++
		}, "result.checks[0].actual (Response time)\n  recorded \"84 ms\", replayed \"85 ms\""},
		{"body fields in stable key order", func(s *engine.Snapshot) {
			s.Scenario.Body["retry_after"] = 45
			s.Scenario.Body["message"] = "Try again"
		}, "result.steps[1].body.message\n  recorded \"Too many requests\", replayed \"Try again\""},
		{"missing and null differ", func(s *engine.Snapshot) {
			s.Scenario.Body["hint"] = nil
		}, "result.steps[1].body.hint\n  recorded <missing>, replayed null"},
		{"baseline", func(s *engine.Snapshot) {
			s.Baseline.Headers["Example"] = "local"
		}, "baseline.steps[1].headers.Example\n  recorded <missing>, replayed \"local\""},
	} {
		t.Run(tt.name, func(t *testing.T) {
			spec, original := exportedFailure(t)
			// Freeze the report before editing any shared fixture body maps.
			saved, err := reportFields(original)
			if err != nil {
				t.Fatal(err)
			}
			tt.change(&spec)
			data, err := json.Marshal(map[string]any{"evidence_version": 1, "snapshot": spec, "report": saved})
			if err != nil {
				t.Fatal(err)
			}
			var out, diagnostic bytes.Buffer
			code, err := run([]string{"verify"}, bytes.NewReader(data), &out, &diagnostic)
			var got verification
			if err != nil || json.Unmarshal(out.Bytes(), &got) != nil {
				t.Fatal(err, out.String())
			}
			want, status := "", 0
			if tt.want != "" {
				want = "bench: replay mismatch for rate-limit\n  " + tt.want + "\n"
				status = 1
			}
			if code != status || got.Matched != (status == 0) || diagnostic.String() != want {
				t.Fatalf("exit %d, matched %t, stderr %q, want %q", code, got.Matched, diagnostic.String(), want)
			}
		})
	}
}

func TestNestedBodyDifference(t *testing.T) {
	d := difference{[]any{1, 2}, []any{1, 3}}
	path, value := d.firstField("result.steps[1].body.checks")
	if path != "result.steps[1].body.checks[1]" || value != (difference{2, 3}) {
		t.Fatal(path, value)
	}
	path, value = (difference{[]any{1}, []any{1, 2}}).firstField("result.steps[1].body.items")
	if path != "result.steps[1].body.items.length" || value != (difference{1, 2}) {
		t.Fatal(path, value)
	}
	long := display("line\n" + strings.Repeat("x", 500) + "tail")
	if strings.Contains(long, "\n") || len(long) > 100 || !strings.HasSuffix(long, `tail"`) {
		t.Fatalf("expected a short single line, got %q", long)
	}
}
