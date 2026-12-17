package main

import (
	"encoding/json"
	"math"
	"slices"
	"strconv"
)

type rawMeasurement struct {
	TxPPS    map[string]*float64         `json:"tx_pps_by_port"`
	Received *count                      `json:"received"`
	Sent     *count                      `json:"sent"`
	Frames   map[string]count            `json:"frame_counts"`
	Percent  *int                        `json:"percent"`
	Tx       map[string]map[string]count `json:"tx_frame_counts"`
	Rates    map[string]*float64         `json:"tx_wire_gbps_by_port"`
	Parallel int                         `json:"parallel"`
	Times    []*float64                  `json:"receiver_seconds"`
	Bps      []*float64                  `json:"receiver_bps"`
	Status   *string                     `json:"status"`
}

func matches(value *float64, want float64) bool {
	return value != nil && *value >= 0 && math.Abs(*value-want) <= math.Max(1e-12, 1e-6*math.Max(*value, want))
}

func histogram(h map[string]count, sizes []int, total count) (float64, bool) {
	if len(h) != len(sizes) {
		return 0, false
	}
	bytes := 0.0
	for _, size := range sizes {
		n, ok := h[strconv.Itoa(size)]
		if !ok || n > total {
			return 0, false
		}
		total -= n
		bytes += float64(size) * float64(n)
	}
	return bytes, total == 0
}

func (t Trial) measurement(data []byte) bool {
	var r rawMeasurement
	if json.Unmarshal(data, &r) != nil || (r.Status != nil && *r.Status != "completed") || t.Seconds > 300 ||
		t.Loopback != slices.Contains(t.Interfaces, "lo") || (t.Loopback && (t.Arch != "linux" || t.Engine != "iperf3")) {
		return false
	}
	directions := 1
	if t.Profile == "tcp-bidirectional" || t.Profile == "bidirectional" {
		directions = 2
	}
	if len(t.Delivered) != directions {
		return false
	}
	seconds := float64(t.Seconds)
	if t.Engine == "iperf3" {
		if t.Environment == "cloud-vm" && r.Percent != nil {
			return false
		}
		if t.Profile == "udp-single" {
			if t.TCP != 0 || t.Sent == 0 || t.Received == 0 || t.Sent < t.Received || t.Delivered[0]%1200 != 0 || t.Delivered[0]/1200 != t.Received ||
				!matches(t.Loss, 100*float64(t.Sent-t.Received)/float64(t.Sent)) {
				return false
			}
		} else if t.Loss != nil || r.Sent != nil || r.Received != nil {
			return false
		}
		if t.Mode == "capacity" || t.PPS != 0 || t.Wire != nil || t.Mpps != nil || r.Frames != nil ||
			r.Parallel != t.Flows || len(r.Times) != directions || len(r.Bps) != directions {
			return false
		}
		sum := 0.0
		for i, v := range t.Delivered {
			d := r.Times[i]
			if d == nil || *d <= 0 || *d > seconds+20 || !matches(r.Bps[i], float64(v)*8 / *d) {
				return false
			}
			sum += *r.Bps[i]
		}
		return matches(t.Gbps, sum/1e9)
	}
	if r.Sent == nil || r.Received == nil || t.Sent == 0 || len(t.Offered) != directions {
		return false
	}
	sizes := []int{512}
	switch t.Profile {
	case "imix":
		sizes = []int{64, 594, 1518}
	case "single", "multiple", "bidirectional":
	default:
		n, _ := strconv.Atoi(t.Profile)
		sizes = []int{n}
	}
	high := t.Mode != "functional"
	if high {
		if r.Percent == nil || *r.Percent < 1 || *r.Percent > 100 || t.Seconds < 5 || t.Load == nil {
			return false
		}
		length, weight := sizes[0]+20, 1
		if len(sizes) == 3 {
			length, weight = 7*84+4*614+1538, 12
		}
		if t.PPS != 100000000*(*r.Percent)*weight/(8*length) {
			return false
		}
	} else if r.Percent != nil || t.PPS < 120 || t.PPS > 12000 || t.Seconds > 60 {
		return false
	}
	if (r.Tx != nil && len(r.Tx) != directions) || (r.Rates != nil && len(r.Rates) != directions) || (r.TxPPS != nil && len(r.TxPPS) != directions) {
		return false
	}
	sent, received := t.Sent, t.Received
	for i, n := range t.Offered {
		d := t.Delivered[i]
		if n == 0 || n > sent || d > n || d > received || math.Abs(float64(n)/(seconds*float64(t.PPS))-1) > 0.005 {
			return false
		}
		sent -= n
		received -= d
		k := strconv.Itoa(i)
		if r.TxPPS != nil && !matches(r.TxPPS[k], float64(n)/seconds) {
			return false
		}
		if high || r.Tx != nil {
			bytes, ok := histogram(r.Tx[k], sizes, n)
			wire := (bytes + float64(n)*20) * 8 / seconds / 1e9
			if !ok || ((high || r.Rates != nil) && !matches(r.Rates[k], wire)) || (high && math.Abs(wire/(float64(*r.Percent)/10)-1) > 0.005) {
				return false
			}
			if directions == 1 {
				for key, count := range r.Frames {
					if count > r.Tx[k][key] {
						return false
					}
				}
			}
		} else if r.Rates != nil && (len(sizes) != 1 || !matches(r.Rates[k], float64(n)*float64(sizes[0]+20)*8/seconds/1e9)) {
			return false
		}
	}
	bytes, ok := histogram(r.Frames, sizes, t.Received)
	return ok && sent == 0 && received == 0 && matches(t.Gbps, bytes*8/seconds/1e9) &&
		matches(t.Wire, (bytes+20*float64(t.Received))*8/seconds/1e9) &&
		matches(t.Mpps, float64(t.Received)/seconds/1e6) && matches(t.Loss, 100*float64(t.Sent-t.Received)/float64(t.Sent))
}
