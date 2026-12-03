package main

import (
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"fmt"
	"math/big"
	"os"
	"strings"

	"github.com/consensys/gnark-crypto/ecc"
	bls12381 "github.com/consensys/gnark-crypto/ecc/bls12-381"
	"github.com/consensys/gnark/backend/groth16"
	"github.com/consensys/gnark/frontend"
	"github.com/consensys/gnark/frontend/cs/r1cs"
	"github.com/consensys/gnark/std/algebra/emulated/sw_emulated"
	"github.com/consensys/gnark/std/math/emulated"
)

// ---- identical circuit to challenge.go ----
type ChallengeCircuit struct {
	S emulated.Element[emulated.BLS12381Fr]        `gnark:",public"`
	P sw_emulated.AffinePoint[emulated.BLS12381Fp] `gnark:",public"`
	A sw_emulated.AffinePoint[emulated.BLS12381Fp] `gnark:",public"`
}

func (c *ChallengeCircuit) Define(api frontend.API) error {
	curve, err := sw_emulated.New[emulated.BLS12381Fp, emulated.BLS12381Fr](
		api, sw_emulated.GetBLS12381Params(),
	)
	if err != nil {
		return err
	}
	fp, err := emulated.NewField[emulated.BLS12381Fp](api)
	if err != nil {
		return err
	}
	fr, err := emulated.NewField[emulated.BLS12381Fr](api)
	if err != nil {
		return err
	}

	fr.AssertIsInRange(&c.S)
	api.AssertIsEqual(fr.IsZero(&c.S), 0)

	curve.AssertIsOnCurve(&c.P)
	curve.AssertIsInSubgroup(&c.P)

	q := curve.ScalarMul(&c.P, &c.S)
	dx := fp.Sub(&q.X, &c.A.X)
	dy := fp.Add(&q.Y, &c.A.Y)

	fp.AssertIsDifferent(&q.X, &c.A.X)
	fp.AssertIsEqual(fp.Mul(fp.Mul(dx, dx), dx), fp.Mul(dy, dy))
	return nil
}

func mustBig(s string) *big.Int {
	n, ok := new(big.Int).SetString(strings.TrimSpace(s), 10)
	if !ok {
		panic("bad integer: " + s)
	}
	return n
}

func main() {
	dir := "."
	if len(os.Args) > 1 {
		dir = os.Args[1]
	}
	a := mustBig(os.Getenv("ELC_A"))
	b := mustBig(os.Getenv("ELC_B"))
	s := mustBig(os.Getenv("ELC_S"))
	px := mustBig(os.Getenv("ELC_PX"))
	py := mustBig(os.Getenv("ELC_PY"))

	fmt.Fprintln(os.Stderr, "[*] compiling circuit ...")
	ccs, err := frontend.Compile(ecc.BN254.ScalarField(), r1cs.NewBuilder, &ChallengeCircuit{})
	if err != nil {
		panic(err)
	}
	fmt.Fprintf(os.Stderr, "[*] ccs: %d constraints, %d public\n", ccs.GetNbConstraints(), ccs.GetNbPublicVariables())

	// proving key
	pkHex, err := os.ReadFile(dir + "/pk.hex")
	if err != nil {
		panic(err)
	}
	pkBytes, err := hex.DecodeString(strings.TrimSpace(string(pkHex)))
	if err != nil {
		panic(err)
	}
	pk := groth16.NewProvingKey(ecc.BN254)
	if _, err := pk.ReadFrom(bytes.NewReader(pkBytes)); err != nil {
		panic(err)
	}

	// verifying key
	vkHex, err := os.ReadFile(dir + "/vk.hex")
	if err != nil {
		panic(err)
	}
	vkBytes, err := hex.DecodeString(strings.TrimSpace(string(vkHex)))
	if err != nil {
		panic(err)
	}
	vk := groth16.NewVerifyingKey(ecc.BN254)
	if _, err := vk.ReadFrom(bytes.NewReader(vkBytes)); err != nil {
		panic(err)
	}

	assignment := &ChallengeCircuit{
		S: emulated.ValueOf[emulated.BLS12381Fr](s),
		P: sw_emulated.AffinePoint[emulated.BLS12381Fp]{
			X: emulated.ValueOf[emulated.BLS12381Fp](px),
			Y: emulated.ValueOf[emulated.BLS12381Fp](py),
		},
		A: sw_emulated.AffinePoint[emulated.BLS12381Fp]{
			X: emulated.ValueOf[emulated.BLS12381Fp](a),
			Y: emulated.ValueOf[emulated.BLS12381Fp](b),
		},
	}

	witness, err := frontend.NewWitness(assignment, ecc.BN254.ScalarField())
	if err != nil {
		panic(err)
	}
	fmt.Fprintln(os.Stderr, "[*] witness built, proving ...")
	proof, err := groth16.Prove(ccs, pk, witness)
	if err != nil {
		panic(err)
	}
	fmt.Fprintln(os.Stderr, "[*] proof generated, verifying ...")
	pubW, err := witness.Public()
	if err != nil {
		panic(err)
	}
	if err := groth16.Verify(proof, vk, pubW); err != nil {
		fmt.Fprintln(os.Stderr, "[!] local verify FAILED:", err)
		os.Exit(1)
	}
	fmt.Fprintln(os.Stderr, "[+] local verify OK")
	var buf bytes.Buffer
	if _, err := proof.WriteTo(&buf); err != nil {
		panic(err)
	}
	fmt.Printf("%s\n", hex.EncodeToString(buf.Bytes()))

	_ = bls12381.G1Affine{}
	_ = rand.Reader
}