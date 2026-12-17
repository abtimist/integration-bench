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
	code, err := run([]string{"check"}, nil, &buf)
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
		if code, err := run([]string{"run", spec.Scenario.ID}, nil, &direct); code != 0 || err != nil {
			t.Fatal(code, err)
		}
		if code, err := run([]string{"replay"}, bytes.NewReader(data), &replay); code != 0 || err != nil {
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
		if code, err := run([]string{"replay"}, strings.NewReader(bad), &buf); code != 2 || err == nil || buf.Len() != 0 {
			t.Fatal("invalid input accepted")
		}
	}
	if err := emit(io.Discard, strings.Repeat("x", maxOutput)); err == nil {
		t.Fatal("oversize output accepted")
	}
	for _, args := range [][]string{nil, {"run", "unknown"}, {"check", "extra"}} {
		if code, err := run(args, nil, io.Discard); code != 2 || err == nil {
			t.Fatal(args)
		}
	}
}
