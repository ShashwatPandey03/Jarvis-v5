package gostack

import "testing"

func TestLIFO(t *testing.T) {
	s := &Stack{}
	s.Push(1)
	s.Push(2)
	if v, ok := s.Pop(); !ok || v != 2 {
		t.Fatalf("got %d %v", v, ok)
	}
}

func TestEmpty(t *testing.T) {
	if _, ok := (&Stack{}).Pop(); ok {
		t.Fatal("empty pop must report false")
	}
}
