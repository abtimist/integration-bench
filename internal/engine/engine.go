// Package engine runs the two synthetic workflows. It does no I/O.
// A version 1 snapshot is self-contained so a replay never consults today's catalog.
package engine

import (
	"errors"
	"fmt"
	"slices"
)

type Body map[string]any

type Fixture struct {
	ID          string            `json:"id,omitempty"`
	Name        string            `json:"name,omitempty"`
	Description string            `json:"description,omitempty"`
	Latency     int               `json:"latency_ms,omitempty"`
	Status      int               `json:"status,omitempty"`
	Headers     map[string]string `json:"headers,omitzero"`
	Body        Body              `json:"body,omitempty"`
	Deliveries  []int             `json:"deliveries_ms,omitempty"`
}

type Request struct {
	Method string `json:"method"`
	Path   string `json:"path"`
	Body   Body   `json:"body"`
}

type Snapshot struct {
	Version  int     `json:"version"`
	Scenario Fixture `json:"scenario"`
	Baseline Fixture `json:"baseline"`
	Request  Request `json:"request"`
	Deadline int     `json:"deadline_ms"`
}

type Check struct {
	Name     string `json:"name"`
	Expected string `json:"expected"`
	Actual   string `json:"actual"`
	Passed   bool   `json:"passed"`
}

type Step struct {
	Name    string            `json:"name"`
	At      int               `json:"at"`
	Detail  string            `json:"detail"`
	Kind    string            `json:"kind"`
	Headers map[string]string `json:"headers"`
	Body    Body              `json:"body"`
	Failed  *bool             `json:"failed,omitempty"` // The initial request has no verdict.
}

type Result struct {
	Passed    bool    `json:"passed"`
	Title     string  `json:"title"`
	Diagnosis string  `json:"diagnosis"`
	Duration  int     `json:"duration"`
	Checks    []Check `json:"checks"`
	Focus     int     `json:"focus"`
	Steps     []Step  `json:"steps"`
}

type Report struct {
	Scenario string `json:"scenario"`
	Group    string `json:"group"`
	Path     string `json:"path"`
	Name     string `json:"name"`
	Result   Result `json:"result"`
	Baseline Result `json:"baseline"`
}

const (
	crmPath   = "/v1/contacts"
	hookPath  = "/hooks/contacts"
	maxOffset = 1_000_000_000
)

func (s Snapshot) validate() error {
	if s.Version != 1 {
		return fmt.Errorf("unsupported snapshot version %d (expected 1)", s.Version)
	}
	if s.Deadline < 1 || s.Deadline > maxOffset || s.Request.Method != "POST" {
		return errors.New("invalid snapshot deadline or method")
	}
	switch s.Scenario.ID {
	case "healthy", "rate-limit", "timeout", "invalid-schema", "expired-auth":
		if s.Request.Path != crmPath || s.Request.Body["name"] == nil || s.Baseline.Status != 201 {
			return errors.New("invalid contact snapshot")
		}
		for _, f := range []Fixture{s.Scenario, s.Baseline} {
			if f.Latency < 0 || f.Latency > maxOffset || len(f.Deliveries) != 0 {
				return errors.New("invalid CRM timing")
			}
			if f.Latency > s.Deadline {
				continue
			}
			if f.Status != 201 && f.Status != 429 && f.Status != 401 {
				return errors.New("unsupported mock response")
			}
		}
	case "duplicate", "delayed":
		id, _ := s.Request.Body["event_id"].(string)
		if s.Request.Path != hookPath || id == "" || s.Request.Body["type"] != "contact.created" {
			return errors.New("invalid webhook snapshot")
		}
		for _, f := range []Fixture{s.Scenario, s.Baseline} {
			d := f.Deliveries
			if len(d) < 1 || len(d) > 2 || !slices.IsSorted(d) || d[0] < 0 || d[len(d)-1] > maxOffset {
				return errors.New("invalid delivery schedule")
			}
		}
	default:
		return errors.New("unknown scenario")
	}
	return nil
}

// Execute evaluates a captured request twice, each time with fresh state.
func Execute(s Snapshot) (Report, error) {
	if err := s.validate(); err != nil {
		return Report{}, err
	}
	group, run := "CRM sync", syncContact
	if s.Request.Path == hookPath {
		group, run = "Webhooks", deliver
	}
	return Report{Scenario: s.Scenario.ID, Group: group, Path: s.Request.Path, Name: s.Scenario.Name,
		Result: run(s, s.Scenario), Baseline: run(s, s.Baseline)}, nil
}

func timing(name string, offset, deadline int) Check {
	return Check{name, fmt.Sprintf("≤ %d ms", deadline), fmt.Sprintf("%d ms", offset), offset <= deadline}
}

func passed(checks []Check) bool {
	return !slices.ContainsFunc(checks, func(c Check) bool { return !c.Passed })
}
