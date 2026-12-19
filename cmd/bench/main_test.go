package main

import (
	"bytes"
	"encoding/json"
	"io"
	"strings"
	"testing"

	"github.com/abtimist/integration-bench/internal/engine"
)

func TestExpectedWorkflowFailurePassesCI(t *testing.T) {
	var buf bytes.Buffer
	code, err := run([]string{"check"}, nil, &buf, io.Discard)
	if code != 0 || err != nil {
		t.Fatal(code, err)
	}
	var rows []outcome
	if err := json.Unmarshal(buf.Bytes(), &rows); err != nil {
		t.Fatal(err)
	}
	if len(rows) != 7 {
		t.Fatal(len(rows))
	}
	for _, r := range rows {
		if !r.Matched || !r.Baseline {
			t.Fatal(r)
		}
		if r.ID == "rate-limit" && (r.Passed || r.Actual.Failure != "HTTP status") {
			t.Fatal(r)
		}
	}
}

func TestUnexpectedSuccessAndDifferentFailureFailCI(t *testing.T) {
	for _, id := range []string{"healthy", "expired-auth"} {
		specs, err := engine.Catalog()
		if err != nil {
			t.Fatal(err)
		}
		var replacement engine.Fixture
		for _, s := range specs {
			if s.Scenario.ID == id {
				replacement = s.Scenario
			}
		}
		replacement.ID = "rate-limit"
		replacement.Latency = 84
		for i, s := range specs {
			if s.Scenario.ID == "rate-limit" {
				specs[i].Scenario = replacement
			}
		}
		code, err := verify(specs, io.Discard)
		if code != 1 || err != nil {
			t.Fatalf("%s instead of rate limit: %d %v", id, code, err)
		}
	}
}

func TestCLIReplayIsIdentical(t *testing.T) {
	specs, err := engine.Catalog()
	if err != nil {
		t.Fatal(err)
	}
	for _, spec := range specs {
		data, err := json.Marshal(spec)
		if err != nil {
			t.Fatal(err)
		}
		var direct, replay bytes.Buffer
		if code, err := run([]string{"run", spec.Scenario.ID}, nil, &direct, io.Discard); code != 0 || err != nil {
			t.Fatal(code, err)
		}
		if code, err := run([]string{"replay"}, bytes.NewReader(data), &replay, io.Discard); code != 0 || err != nil {
			t.Fatal(code, err)
		}
		if !bytes.Equal(direct.Bytes(), replay.Bytes()) {
			t.Fatal(spec.Scenario.ID)
		}
	}
}

func TestBoundedProtocol(t *testing.T) {
	for _, bad := range []string{"", "[]", "{}", "{} {}", strings.Repeat(" ", maxInput+1)} {
		var buf bytes.Buffer
		if code, err := run([]string{"replay"}, strings.NewReader(bad), &buf, io.Discard); code != 2 || err == nil || buf.Len() != 0 {
			t.Fatal("invalid input accepted")
		}
	}
	if err := emit(io.Discard, strings.Repeat("x", maxOutput)); err == nil {
		t.Fatal("oversize output accepted")
	}
	for _, args := range [][]string{nil, {"run", "unknown"}, {"check", "extra"}} {
		if code, err := run(args, nil, io.Discard, io.Discard); code != 2 || err == nil {
			t.Fatal(args)
		}
	}
}

func TestEvidenceRecomputesVerdict(t *testing.T) {
	specs, err := engine.Catalog()
	if err != nil {
		t.Fatal(err)
	}
	var spec engine.Snapshot
	for _, s := range specs {
		if s.Scenario.ID == "rate-limit" {
			spec = s
		}
	}
	evidence := map[string]any{"evidence_version": 1, "snapshot": spec, "report": map[string]any{"result": map[string]any{"passed": true}}}
	input, err := json.Marshal(evidence)
	if err != nil {
		t.Fatal(err)
	}
	var out bytes.Buffer
	code, err := run([]string{"replay"}, bytes.NewReader(input), &out, io.Discard)
	if err != nil || code != 0 {
		t.Fatal(err, code)
	}
	var report engine.Report
	if err := json.Unmarshal(out.Bytes(), &report); err != nil {
		t.Fatal(err)
	}
	if report.Result.Passed || report.Result.Title != "Rate limit exceeded" {
		t.Fatal(report.Result)
	}
}

func TestInvalidEvidence(t *testing.T) {
	specs, err := engine.Catalog()
	if err != nil {
		t.Fatal(err)
	}
	for _, change := range []func(map[string]any){
		func(e map[string]any) { e["evidence_version"] = 2 },
		func(e map[string]any) { delete(e, "report") },
		func(e map[string]any) { delete(e, "snapshot") },
		func(e map[string]any) { e["extra"] = true },
		func(e map[string]any) { s := specs[0]; s.Request.Path = "/unknown"; e["snapshot"] = s },
		func(e map[string]any) { s := specs[0]; s.Version = 2; e["snapshot"] = s },
	} {
		e := map[string]any{"evidence_version": 1, "snapshot": specs[0], "report": map[string]any{"id": 1}}
		change(e)
		input, err := json.Marshal(e)
		if err != nil {
			t.Fatal(err)
		}
		code, err := run([]string{"replay"}, bytes.NewReader(input), io.Discard, io.Discard)
		if code != 2 || err == nil {
			t.Fatalf("accepted bad evidence: %s", input)
		}
	}
}
