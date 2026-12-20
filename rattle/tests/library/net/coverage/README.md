# SCTP requirement evidence

The [matrix](requirements.csv) indexes 1,079 occurrences of uppercase requirement keywords in [RFC 3758](https://www.rfc-editor.org/rfc/rfc3758), [RFC 4895](https://www.rfc-editor.org/rfc/rfc4895.html), [RFC 5061](https://www.rfc-editor.org/rfc/rfc5061.html), [RFC 6525](https://www.rfc-editor.org/rfc/rfc6525), [RFC 6951](https://www.rfc-editor.org/rfc/rfc6951) and [RFC 9260](https://www.rfc-editor.org/rfc/rfc9260). Use it to trace an individual rule to the code, proof and test that support a specific claim.

Read the [handshake walkthrough](../../../../docs/SCTP_HANDSHAKE.md) to trace a cookie check from the RFC into a proof. For the reverse lookup, the [proof catalogue](../../../../docs/SCTP_PROOFS.md) links individual contracts and theorems to the rules they support.

For example, `9260/6.3.1/04` means the fourth keyword occurrence in [RFC 9260 §6.3.1](https://www.rfc-editor.org/rfc/rfc9260.html#section-6.3.1-2.5.1). The row records the [timing decision](../../../../library/sctp_transport/src/lib.rt#L143-L154), its `ack_timing:karn` postcondition and a [window reopening test](../../../../library/sctp_engine/src/tests.rt#L249). That postcondition assumes the caller correctly classifies retransmissions. The test exercises one way that classification can go wrong.

## How to read a row

* `line` counts LF-delimited lines in the RFC Editor plain text starting at one. Within a section, occurrences are numbered from one in reading order. A phrase such as `MUST NOT` counts once, even across a page break.
* `unmapped` means no reviewed evidence has been linked. It leaves the implementation status open.
* `partial` identifies a specific scope. It requires implementation and test links. A proof link, where present, covers the stated part under the [model assumptions](../../../../docs/SCTP_ENGINE.md#assumptions-and-limits).
* Reserve `covered` for a reviewed whole obligation with implementation, proof and test links.
* Paths start at `rattle/`. The suffix after `#` names a declaration. A contract uses `function:clause`, with `unnamed` for an unlabeled postcondition. An AnTT proof names the public theorem.

The inventory starts at the first numbered body section, omits the terminology list in §2 and retains recommendations, permissions and table entries. One sentence may have several rows. Some procedures, including the timer steps in [RFC 9260 §6.3.2](https://www.rfc-editor.org/rfc/rfc9260#section-6.3.2), have no uppercase keywords of their own. The counts measure traceability. They cannot establish a percentage of SCTP conformance.

## Reproduce the checks

From this directory, using Python 3.9 or later and the standard library, run the following commands.

```sh
python3 check.py
python3 test_coverage.py
python3 check.py --base origin/main
```

The checker validates the pinned index and resolves declaration names, named contracts and test attributes. For the [UDP fixture](../sctp_engine_udp.rt), a named test case must have a direct call in `main`. The [two-link test](../sctp_links/src/main.rt) uses its standalone `main` entry point. Comparing with a Git baseline rejects removed or downgraded rows and lost proof links. A refactor may change the target of a link if the new declaration resolves. Reviewers still need to confirm the new claim has the same meaning.

To audit the index against independent copies of the RFC texts, download the exact files into a temporary directory. [The extractor](inventory.py) checks each file's SHA-256 before comparing the ordered triples of identifier, line and keyword.

```sh
dir=$(mktemp -d)
for n in 3758 4895 5061 6525 6951 9260; do
  curl --fail --silent --show-error "https://www.rfc-editor.org/rfc/rfc$n.txt" -o "$dir/$n.txt"
done
python3 check.py --sources "$dir"
```

[CI](../../../../../.github/workflows/sctp-coverage.yml) runs the reference checks and checks the SCTP AnTT specification libraries without a proof cache. To verify the executable Rattle contracts and run the packet tests, use [check-sctp.sh](../check-sctp.sh) after [bootstrap](../../../../docs/SCTP.md#bootstrap-from-scratch).
