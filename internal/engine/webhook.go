package engine

import (
	"fmt"
	"strconv"
)

// Only the first receipt of an event writes its contact. Each run has its own store.
type receiver map[string]any

func (r receiver) receive(id string, contact any) Body {
	action := "duplicate_ignored"
	if _, seen := r[id]; !seen {
		r[id] = contact
		action = "applied"
	}
	return Body{"event_id": id, "status": 200, "action": action, "writes": len(r)}
}

func deliver(s Snapshot, f Fixture) Result {
	event := s.Request.Body
	id := event["event_id"].(string) // validated before dispatch
	steps := []Step{{Name: "Event emitted", Detail: "contact.created", Kind: "Event",
		Headers: map[string]string{"Content-Type": "application/json"}, Body: event}}
	store := make(receiver)
	for i, offset := range f.Deliveries {
		receipt := store.receive(id, event["contact"])
		detail := "200 · Applied"
		if receipt["action"] == "duplicate_ignored" {
			detail = "200 · Duplicate ignored"
		}
		late := i == 0 && offset > s.Deadline
		steps = append(steps, Step{Name: fmt.Sprintf("Delivery %d", i+1), At: offset, Detail: detail,
			Kind: "Processing details", Body: receipt, Headers: map[string]string{}, Failed: &late})
	}
	first := f.Deliveries[0]
	checks := []Check{timing("First delivery", first, s.Deadline),
		{"Contact writes", "1", strconv.Itoa(len(store)), len(store) == 1}}
	out := Result{Duration: steps[len(steps)-1].At, Steps: steps, Focus: len(steps) - 1, Checks: checks, Passed: passed(checks)}
	switch {
	case len(store) != 1:
		out.Title = "Unexpected write count"
		out.Diagnosis = fmt.Sprintf("Expected one contact write for the event, got %d.", len(store))
	case first > s.Deadline:
		out.Title = "Delivery target missed"
		out.Diagnosis = fmt.Sprintf("The event arrived %d ms late. The receiver still acknowledged it and wrote the contact once.", first-s.Deadline)
	case len(f.Deliveries) > 1:
		out.Title = "Duplicate safely ignored"
		out.Diagnosis = fmt.Sprintf("Event %s arrived twice. The receiver recognized the same event ID and wrote the contact once.", id)
	default:
		out.Title = "Event processed"
		out.Diagnosis = "The receiver wrote the contact once."
	}
	return out
}
