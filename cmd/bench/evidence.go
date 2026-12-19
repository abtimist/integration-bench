package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"reflect"

	"github.com/abtimist/integration-bench/internal/engine"
)

type difference struct {
	Recorded any `json:"recorded"`
	Replayed any `json:"replayed"`
}

type verification struct {
	Scenario       string                `json:"scenario"`
	Group          string                `json:"group"`
	Path           string                `json:"path"`
	Matched        bool                  `json:"matched"`
	WorkflowPassed bool                  `json:"workflow_passed"`
	BaselinePassed bool                  `json:"baseline_passed"`
	Checks         []engine.Check        `json:"checks"`
	Differences    map[string]difference `json:"differences,omitempty"`
}

// Decode both reports into the same JSON value types. Key order and indentation
// can change as a report moves through SQLite, Python and a downloaded file.
func reportFields(report engine.Report) (map[string]any, error) {
	data, err := json.Marshal(report)
	if err != nil {
		return nil, err
	}
	var fields map[string]any
	err = json.Unmarshal(data, &fields)
	return fields, err
}

func validateRecorded(saved map[string]any) error {
	if saved == nil {
		return errors.New("verify needs a file from Export run. Use replay for a bare snapshot")
	}
	// The three SQLite fields describe the original installation only.
	delete(saved, "id")
	delete(saved, "created")
	delete(saved, "parent")

	// Round-trip through the v1 type so omitted values (even passed=false)
	// and malformed fields are input errors, separate from a changed result.
	data, err := json.Marshal(saved)
	if err != nil {
		return err
	}
	var recorded engine.Report
	if err := json.Unmarshal(data, &recorded); err != nil {
		return errors.New("invalid recorded report in exported run")
	}
	normalized, err := reportFields(recorded)
	if err != nil || !reflect.DeepEqual(saved, normalized) ||
		len(recorded.Result.Checks) == 0 || len(recorded.Baseline.Checks) == 0 ||
		len(recorded.Result.Steps) == 0 || len(recorded.Baseline.Steps) == 0 {
		return errors.New("expected a complete v1 report with result and baseline")
	}
	return nil
}

func verifyEvidence(spec engine.Snapshot, saved map[string]any, out, stderr io.Writer) (int, error) {
	if err := validateRecorded(saved); err != nil {
		return 2, err
	}
	replayed, err := engine.Execute(spec)
	if err != nil {
		return 2, err
	}
	actual, err := reportFields(replayed)
	if err != nil {
		return 2, err
	}
	// Compare every engine field, grouping checks and timeline steps by trace.
	changes := make(map[string]difference)
	compare := func(key string, before, after any) {
		if !reflect.DeepEqual(before, after) {
			changes[key] = difference{before, after}
		}
	}
	for key, value := range actual {
		if key == "result" || key == "baseline" {
			for field, v := range value.(map[string]any) {
				compare(key+"."+field, saved[key].(map[string]any)[field], v)
			}
		} else {
			compare(key, saved[key], value)
		}
	}
	result := verification{
		Scenario: replayed.Scenario, Group: replayed.Group, Path: replayed.Path,
		Matched: len(changes) == 0, WorkflowPassed: replayed.Result.Passed,
		BaselinePassed: replayed.Baseline.Passed, Checks: replayed.Result.Checks,
		Differences: changes,
	}
	if err := emit(out, result); err != nil {
		return 2, err
	}
	if !result.Matched {
		fmt.Fprintln(stderr, result.mismatch())
		return 1, nil
	}
	return 0, nil
}
