package engine

import (
	"encoding/json"
	"os"
	"reflect"
	"testing"
)

// Frozen at 6d7e2e1 by executing the original Python engine before migration.
// Compare decoded objects so JSON key order has no bearing on parity.
type legacyCase struct {
	Spec   Snapshot
	Report json.RawMessage
}

func history(t *testing.T) map[string]legacyCase {
	t.Helper()
	data, err := os.ReadFile("testdata/v1.json")
	if err != nil {
		t.Fatal(err)
	}
	var cases map[string]legacyCase
	if err = json.Unmarshal(data, &cases); err != nil {
		t.Fatal(err)
	}
	if len(cases) != 7 {
		t.Fatalf("want seven v1 cases, got %d", len(cases))
	}
	return cases
}

func TestVersionOneReports(t *testing.T) {
	for id, c := range history(t) {
		t.Run(id, func(t *testing.T) {
			report, err := Execute(c.Spec)
			if err != nil {
				t.Fatal(err)
			}
			got, err := json.Marshal(report)
			if err != nil {
				t.Fatal(err)
			}
			var original, current any
			if err := json.Unmarshal(c.Report, &original); err != nil {
				t.Fatal(err)
			}
			if err := json.Unmarshal(got, &current); err != nil {
				t.Fatal(err)
			}
			if !reflect.DeepEqual(original, current) {
				t.Fatalf("changed saved report: %s", got)
			}
			if !report.Baseline.Passed {
				t.Fatal("baseline failed")
			}
		})
	}
}

func TestReceiverKeysByID(t *testing.T) {
	store := make(receiver)
	for _, id := range []string{"a", "b", "b", "a"} {
		store.receive(id, "same contact")
	}
	if len(store) != 2 {
		t.Fatal(store)
	}
}

func TestTimeBoundaries(t *testing.T) {
	cases := history(t)
	for _, id := range []string{"healthy", "delayed"} {
		s := cases[id].Spec
		for _, at := range []int{s.Deadline, s.Deadline + 1, maxOffset} {
			if id == "healthy" {
				s.Scenario.Latency = at
			} else {
				s.Scenario.Deliveries = []int{at}
			}
			report, err := Execute(s)
			if err != nil {
				t.Fatal(err)
			}
			wantDuration := at
			if id == "healthy" {
				wantDuration = min(s.Deadline, at)
			}
			if report.Result.Passed != (at <= s.Deadline) || report.Result.Duration != wantDuration {
				t.Fatalf("%s at %d: %+v", id, at, report)
			}
		}
	}
}

func TestRejectUnknownSnapshot(t *testing.T) {
	cases := history(t)
	for _, change := range []func(*Snapshot){
		func(s *Snapshot) { s.Version++ }, func(s *Snapshot) { s.Scenario.ID = "other" },
		func(s *Snapshot) { s.Request.Path = "/unknown" }, func(s *Snapshot) { s.Scenario.Deliveries = nil },
		func(s *Snapshot) { s.Scenario.Deliveries = []int{20, 10} }, func(s *Snapshot) { s.Deadline = -1 },
	} {
		s := cases["duplicate"].Spec
		change(&s)
		if _, err := Execute(s); err == nil {
			t.Fatal("accepted invalid snapshot")
		}
	}
}

func TestCatalogMatchesOriginalInputs(t *testing.T) {
	specs, err := Catalog()
	if err != nil {
		t.Fatal(err)
	}
	cases := history(t)
	if len(specs) != len(cases) {
		t.Fatal("changed catalog size")
	}
	for _, spec := range specs {
		got, _ := json.Marshal(spec)
		want, _ := json.Marshal(cases[spec.Scenario.ID].Spec)
		if string(got) != string(want) {
			t.Fatalf("%s differs from original snapshot", spec.Scenario.ID)
		}
	}
}
