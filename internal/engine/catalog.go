package engine

import (
	_ "embed"
	"encoding/json"
	"errors"
)

//go:embed scenarios.json
var fixtures []byte

// Catalog builds new inputs. Replay uses only the captured Snapshot.
func Catalog() ([]Snapshot, error) {
	var profiles []Fixture
	if err := json.Unmarshal(fixtures, &profiles); err != nil {
		return nil, err
	}
	byID := map[string]Fixture{}
	for _, f := range profiles {
		if _, ok := byID[f.ID]; ok {
			return nil, errors.New("duplicate scenario ID")
		}
		byID[f.ID] = f
	}
	var specs []Snapshot
	for _, profile := range profiles {
		contact := Body{"name": "Avery Chen", "email": "avery@example.test"}
		s := Snapshot{Version: 1, Scenario: profile, Baseline: byID["healthy"],
			Request: Request{"POST", crmPath, contact}, Deadline: 1000}
		if len(profile.Deliveries) > 0 {
			contact["id"] = "ct_0142"
			s.Request = Request{"POST", hookPath, Body{
				"event_id": "evt_0081", "type": "contact.created", "contact": contact}}
			s.Baseline = Fixture{Deliveries: []int{42}}
			s.Deadline = 500
		}
		if err := s.validate(); err != nil {
			return nil, err
		}
		specs = append(specs, s)
	}
	return specs, nil
}
