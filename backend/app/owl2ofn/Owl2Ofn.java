import java.io.BufferedOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStream;

import org.semanticweb.owlapi.apibinding.OWLManager;
import org.semanticweb.owlapi.io.OWLFunctionalSyntaxOntologyFormat;
import org.semanticweb.owlapi.io.RDFXMLOntologyFormat;
import org.semanticweb.owlapi.model.OWLOntology;
import org.semanticweb.owlapi.model.OWLOntologyFormat;
import org.semanticweb.owlapi.model.OWLOntologyManager;
import org.coode.owlapi.turtle.TurtleOntologyFormat;

/**
 * Convert an ontology document between OWLAPI-supported syntaxes.
 *
 * Usage: Owl2Ofn <input> <output>
 * The output format is selected from the output file extension:
 *   .ofn -> OWL Functional-Style Syntax
 *   .owl/.rdf -> RDF/XML
 *   .ttl -> Turtle
 */
public final class Owl2Ofn {

    private Owl2Ofn() {}

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("usage: Owl2Ofn <input> <output>");
            System.exit(2);
        }

        OWLOntologyManager manager = OWLManager.createOWLOntologyManager();
        OWLOntology ontology = manager.loadOntologyFromOntologyDocument(new File(args[0]));

        String output = args[1].toLowerCase();
        OWLOntologyFormat format;
        if (output.endsWith(".ofn") || output.endsWith(".fss")) {
            format = new OWLFunctionalSyntaxOntologyFormat();
        } else if (output.endsWith(".ttl")) {
            format = new TurtleOntologyFormat();
        } else {
            format = new RDFXMLOntologyFormat();
        }

        OutputStream out = new BufferedOutputStream(new FileOutputStream(new File(args[1])));
        try {
            manager.saveOntology(ontology, format, out);
        } finally {
            out.close();
        }
    }
}
