.PHONY: test release clean

# Tests need Linux (xattrs, ACLs, root-owned files); run them on EL9 or in a Linux container.
test:
	python3 -m unittest discover -s tests -v

# Set SIGN=<gpg key id> to also write a detached signature.
release:
	python3 tools/build-release $(if $(SIGN),--sign $(SIGN))

clean:
	rm -rf dist
